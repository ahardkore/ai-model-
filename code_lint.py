"""Bounded stdlib-AST lint for Python proposals (foundation audit #45).

``lint_source`` reports syntax errors, bare ``except:`` handlers, and names
that are loaded but never bound in any enclosing scope (the classic
hallucinated-name draft failure), plus warning-only findings for unused
imports and insecure call patterns (``shell=True``, disabled TLS
verification, weak hashes, pickle deserialization), using a conservative
order-independent
scope analysis: a name bound anywhere in scope counts as defined, star
imports suppress undefined-name findings in their scope subtree, and class
namespaces stay invisible to nested functions. ``introduced`` keeps only
findings a proposal actually adds (matched by rule+detail against the
previous content), mirroring ``autonomy_policy.safety`` delta semantics:
error-severity findings gate autonomous application to owner review,
warnings are reported. Static analysis only — nothing is imported or run.
"""
import ast
import builtins
from collections import Counter

MAX_SOURCE_BYTES = 256 * 1024
_BUILTINS = frozenset(dir(builtins))


class _Scope:
    __slots__ = ('kind', 'parent', 'names', 'star', 'declared_global', 'declared_nonlocal')

    def __init__(self, kind, parent):
        self.kind = kind
        self.parent = parent
        self.names = set()
        self.star = False
        self.declared_global = set()
        self.declared_nonlocal = set()


def _bind_target(target, scope):
    if isinstance(target, ast.Name):
        scope.names.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            _bind_target(element, scope)
    elif isinstance(target, ast.Starred):
        _bind_target(target.value, scope)


def _bind_params(arguments, scope):
    pool = list(getattr(arguments, 'posonlyargs', [])) + list(arguments.args) + list(arguments.kwonlyargs)
    for arg in pool:
        scope.names.add(arg.arg)
    if arguments.vararg is not None:
        scope.names.add(arguments.vararg.arg)
    if arguments.kwarg is not None:
        scope.names.add(arguments.kwarg.arg)


class _Walker:
    def __init__(self):
        self.module = _Scope('module', None)
        self.loads = []
        self.bare_excepts = []
        self.imports = {}
        self.exported = set()
        self.module_aliases = {}
        self.direct_weak = {}
        self.patterns = []

    def _walk_annotation(self, node, scope):
        # String annotations are resolved by name when evaluated, so names
        # inside them count as uses (and must resolve). Non-string annotation
        # nodes are walked structurally for Name loads.
        if node is None:
            return
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                parsed = ast.parse(node.value, mode='eval')
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                return
            self._walk_annotation(parsed.body, scope)
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            self.loads.append((node.id, scope, node.lineno))
            return
        for child in ast.iter_child_nodes(node):
            self._walk_annotation(child, scope)

    def _walk_arguments(self, arguments, scope):
        # Defaults evaluate in the enclosing scope; annotations resolve there
        # too. Parameter names themselves bind in the new function scope.
        pool = list(getattr(arguments, 'posonlyargs', [])) + list(arguments.args) \
            + list(arguments.kwonlyargs)
        if arguments.vararg is not None:
            pool.append(arguments.vararg)
        if arguments.kwarg is not None:
            pool.append(arguments.kwarg)
        for argument in pool:
            self._walk_annotation(argument.annotation, scope)
        for default in list(arguments.defaults) + list(arguments.kw_defaults):
            if default is not None:
                self.walk(default, scope)

    def walk(self, node, scope):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope.names.add(node.name)
            for decorator in node.decorator_list:
                self.walk(decorator, scope)
            self._walk_arguments(node.args, scope)
            self._walk_annotation(node.returns, scope)
            inner = _Scope('function', scope)
            _bind_params(node.args, inner)
            for statement in node.body:
                self.walk(statement, inner)
            return
        if isinstance(node, ast.ClassDef):
            scope.names.add(node.name)
            for decorator in node.decorator_list:
                self.walk(decorator, scope)
            for base in node.bases:
                self.walk(base, scope)
            for keyword in node.keywords:
                self.walk(keyword.value, scope)
            inner = _Scope('class', scope)
            for statement in node.body:
                self.walk(statement, inner)
            return
        if isinstance(node, ast.Lambda):
            self._walk_arguments(node.args, scope)
            inner = _Scope('function', scope)
            _bind_params(node.args, inner)
            self.walk(node.body, inner)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            inner = _Scope('comprehension', scope)
            for generator in node.generators:
                self.walk(generator.iter, inner)
                _bind_target(generator.target, inner)
                self.walk(generator.target, inner)
                for condition in generator.ifs:
                    self.walk(condition, inner)
            if isinstance(node, ast.DictComp):
                self.walk(node.key, inner)
                self.walk(node.value, inner)
            else:
                self.walk(node.elt, inner)
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split('.')[0]
                scope.names.add(bound)
                if alias.name.split('.')[0] != '__future__':
                    self.imports.setdefault(bound, node.lineno)
                if alias.name in ('hashlib', 'pickle'):
                    self.module_aliases[alias.asname or alias.name] = alias.name
            return
        if isinstance(node, ast.ImportFrom):
            if node.module == '__future__':
                return
            for alias in node.names:
                if alias.name == '*':
                    scope.star = True
                else:
                    bound = alias.asname or alias.name
                    scope.names.add(bound)
                    self.imports.setdefault(bound, node.lineno)
                    if node.module == 'hashlib' and alias.name in ('md5', 'sha1'):
                        self.direct_weak[bound] = ('weak-hash', 'hashlib.' + alias.name)
                    elif node.module == 'pickle' and alias.name in ('loads', 'load'):
                        self.direct_weak[bound] = ('pickle-deserialization', 'pickle.' + alias.name)
            return
        if isinstance(node, ast.Global):
            scope.declared_global.update(node.names)
            return
        if isinstance(node, ast.Nonlocal):
            scope.declared_nonlocal.update(node.names)
            return
        if isinstance(node, ast.Call):
            self._check_call(node)
            for child in ast.iter_child_nodes(node):
                self.walk(child, scope)
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            self.loads.append((node.id, scope, node.lineno))
            return
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                self.bare_excepts.append(node.lineno)
            if node.name:
                scope.names.add(node.name)
            if node.type is not None:
                self.walk(node.type, scope)
            for statement in node.body:
                self.walk(statement, scope)
            return
        if isinstance(node, (ast.MatchAs, ast.MatchStar)):
            if node.name:
                scope.names.add(node.name)
            if getattr(node, 'pattern', None) is not None:
                self.walk(node.pattern, scope)
            return
        if isinstance(node, ast.MatchMapping):
            if node.rest:
                scope.names.add(node.rest)
            for key_node in node.keys:
                self.walk(key_node, scope)
            for pattern in node.patterns:
                self.walk(pattern, scope)
            return
        if isinstance(node, ast.NamedExpr):
            _bind_target(node.target, scope)
            self.walk(node.value, scope)
            return
        if isinstance(node, ast.Assign):
            for target in node.targets:
                _bind_target(target, scope)
                if isinstance(target, ast.Name) and target.id == '__all__' \
                        and isinstance(node.value, (ast.List, ast.Tuple)):
                    for element in node.value.elts:
                        if isinstance(element, ast.Constant) and isinstance(element.value, str):
                            self.exported.add(element.value)
        elif isinstance(node, ast.AnnAssign):
            _bind_target(node.target, scope)
            if isinstance(node.target, (ast.Attribute, ast.Subscript)):
                self.walk(node.target, scope)
            self._walk_annotation(node.annotation, scope)
            if node.value is not None:
                self.walk(node.value, scope)
            return
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name):
                self.loads.append((node.target.id, scope, node.target.lineno))
            _bind_target(node.target, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self.walk(node.iter, scope)
            _bind_target(node.target, scope)
            for statement in node.body + node.orelse:
                self.walk(statement, scope)
            return
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self.walk(item.context_expr, scope)
                if item.optional_vars is not None:
                    _bind_target(item.optional_vars, scope)
                    self.walk(item.optional_vars, scope)
            for statement in node.body:
                self.walk(statement, scope)
            return
        for child in ast.iter_child_nodes(node):
            self.walk(child, scope)

    def _check_call(self, node):
        for keyword in node.keywords:
            if keyword.arg == 'shell' and isinstance(keyword.value, ast.Constant) \
                    and keyword.value.value is True:
                line = getattr(keyword, 'lineno', node.lineno) or node.lineno
                self.patterns.append(('shell-true', line, 'shell=True'))
            elif keyword.arg == 'verify' and isinstance(keyword.value, ast.Constant) \
                    and keyword.value.value is False:
                line = getattr(keyword, 'lineno', node.lineno) or node.lineno
                self.patterns.append(('tls-verification-disabled', line, 'verify=False'))
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            real = self.module_aliases.get(func.value.id)
            if real == 'hashlib' and func.attr in ('md5', 'sha1'):
                self.patterns.append(('weak-hash', node.lineno, 'hashlib.' + func.attr))
            elif real == 'pickle' and func.attr in ('loads', 'load'):
                self.patterns.append(('pickle-deserialization', node.lineno, 'pickle.' + func.attr))
        elif isinstance(func, ast.Name) and func.id in self.direct_weak:
            rule, detail = self.direct_weak[func.id]
            self.patterns.append((rule, node.lineno, detail))


def _resolved(name, scope, module):
    if name in _BUILTINS:
        return True
    crossed_function = False
    current = scope
    while current is not None:
        if name in current.declared_global:
            return name in module.names or module.star
        if name in current.declared_nonlocal:
            up = current.parent
            while up is not None and up.kind != 'module':
                if up.kind != 'class' and name in up.names:
                    return True
                if up.star:
                    return True
                up = up.parent
            return name in module.names or module.star
        if current.star:
            return True
        visible = not (current.kind == 'class' and current is not scope and crossed_function)
        if visible and name in current.names:
            return True
        if current.kind == 'function':
            crossed_function = True
        current = current.parent
    return False


def lint_source(text, path=''):
    """Lint one Python source; findings are {path, line, rule, detail, severity}."""
    if not isinstance(text, str) or len(text.encode('utf-8', 'replace')) > MAX_SOURCE_BYTES:
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return [dict(path=path, line=getattr(exc, 'lineno', 0) or 0, rule='syntax-error',
                     detail=str(getattr(exc, 'msg', exc))[:120], severity='error')]
    walker = _Walker()
    for statement in tree.body:
        walker.walk(statement, walker.module)
    lines = text.splitlines()
    findings = []
    for lineno in walker.bare_excepts:
        detail = lines[lineno - 1].strip()[:80] if 0 < lineno <= len(lines) else ''
        findings.append(dict(path=path, line=lineno, rule='bare-except',
                             detail=detail, severity='warning'))
    undefined = {}
    for name, scope, lineno in walker.loads:
        if name not in undefined and not _resolved(name, scope, walker.module):
            undefined[name] = lineno
    for name, lineno in undefined.items():
        findings.append(dict(path=path, line=lineno, rule='undefined-name',
                             detail=name, severity='error'))
    used_names = {name for name, _scope, _line in walker.loads} | walker.exported
    for name, lineno in walker.imports.items():
        if name not in used_names:
            findings.append(dict(path=path, line=lineno, rule='unused-import',
                                 detail=name, severity='warning'))
    for rule, lineno, detail in walker.patterns:
        findings.append(dict(path=path, line=lineno, rule=rule,
                             detail=detail, severity='warning'))
    return sorted(findings, key=lambda finding: (finding['line'], finding['rule'], finding['detail']))


def suggest_fixes(source, path='draft.py'):
    """Candidate fixes for the two safe, mechanical lint rules (audit #45).

    Returns ``(fixed_source, applied)`` where ``applied`` lists
    ``{rule, line, detail}`` dicts. Only single-alias, single-line unused
    imports are removed and bare ``except:`` gains ``Exception`` by
    inserting text at the handler's own column — multi-alias/multi-line
    imports are left untouched rather than rewritten. If the result does
    not parse, the original source is returned unchanged with no applied
    fixes. Nothing here is ever applied automatically; callers present
    the candidate in the normal proposal/review flow.
    """
    if not isinstance(source, str):
        raise ValueError('Lint fixes need source text.')
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return source, []
    lines = source.splitlines()
    import_nodes = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            import_nodes.setdefault(node.lineno, []).append(node)
    deletions = set()
    insertions = {}
    applied = []
    for finding in lint_source(source, path):
        if finding['rule'] != 'unused-import':
            continue
        for node in import_nodes.get(finding['line'], []):
            if len(node.names) != 1 or node.lineno != node.end_lineno:
                continue
            alias = node.names[0]
            if isinstance(node, ast.Import):
                bound = alias.asname or alias.name.split('.')[0]
            elif alias.name == '*':
                continue
            else:
                bound = alias.asname or alias.name
            if bound != finding['detail']:
                continue
            segment = ast.get_source_segment(source, node)
            if segment is None or segment.strip() != lines[node.lineno - 1].strip():
                continue  # Line carries other code/comments; leave it alone.
            deletions.add(node.lineno - 1)
            applied.append(dict(rule='unused-import', line=node.lineno,
                                detail=finding['detail']))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            index = node.lineno - 1
            if index in deletions or not 0 <= index < len(lines):
                continue
            column = node.col_offset
            line = lines[index]
            if line[column:column + 6] != 'except':
                continue
            insertions.setdefault(index, []).append((column + 6, ' Exception'))
            applied.append(dict(rule='bare-except', line=node.lineno,
                                detail='except:'))
    if not applied:
        return source, []
    fixed_lines = []
    for index, line in enumerate(lines):
        if index in deletions:
            continue
        for column, text in sorted(insertions.get(index, []), reverse=True):
            line = line[:column] + text + line[column:]
        fixed_lines.append(line)
    fixed = '\n'.join(fixed_lines)
    if source.endswith('\n'):
        fixed += '\n'
    try:
        ast.parse(fixed)
    except (SyntaxError, ValueError, RecursionError):
        return source, []
    applied.sort(key=lambda item: (item['line'], item['rule']))
    return fixed, applied


def introduced(before, after, path=''):
    """Lint findings in ``after`` not already present in ``before`` (by rule+detail)."""
    seen = Counter((finding['rule'], finding['detail']) for finding in lint_source(before, path))
    fresh = []
    for finding in lint_source(after, path):
        key = (finding['rule'], finding['detail'])
        if seen.get(key, 0) > 0:
            seen[key] -= 1
        else:
            fresh.append(finding)
    return fresh
