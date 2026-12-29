"""Conservative AST rename refactoring (foundation audit #32).

``rename_top_level`` renames one module-level function or class and all
of its references inside the same source, via the stdlib AST. It is
deliberately narrow and refuses (``ValueError``) whenever the rename
could be wrong: the old name must be a top-level definition, the new
name must be unused anywhere in the module, and the old name must not be
bound by any parameter, local assignment, comprehension target, ``with``
target, or import in any scope (shadowing). Output is ``ast.unparse``
text, so comments and formatting are not preserved — treat the result
as a draft for the normal review flow, never as an automatic rewrite.
Method/local renames and cross-module renames are out of scope.
"""
import ast
import keyword
import re

MAX_SOURCE_BYTES = 256 * 1024


def _check_name(name, label):
    if not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError('%s must be a valid, non-keyword identifier.' % label)


def _collect(tree):
    top_level = set()
    bound_new_names = set()
    shadowed_old = set()
    top_level_ids = {id(node) for node in tree.body
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}

    def note_binding(name):
        bound_new_names.add(name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Lambda):
            arguments = list(node.args.posonlyargs) + list(node.args.args) \
                + list(node.args.kwonlyargs)
            if node.args.vararg:
                arguments.append(node.args.vararg)
            if node.args.kwarg:
                arguments.append(node.args.kwarg)
            for argument in arguments:
                note_binding(argument.arg)
                shadowed_old.add(argument.arg)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                note_binding(node.name)
                shadowed_old.add(node.name)  # `except E as name` binds handler-locally
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            note_binding(node.name)
            if id(node) not in top_level_ids:
                shadowed_old.add(node.name)  # nested def/class binds the name locally
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                arguments = list(node.args.posonlyargs) + list(node.args.args) \
                    + list(node.args.kwonlyargs)
                if node.args.vararg:
                    arguments.append(node.args.vararg)
                if node.args.kwarg:
                    arguments.append(node.args.kwarg)
                for argument in arguments:
                    note_binding(argument.arg)
                    shadowed_old.add(argument.arg)
        elif isinstance(node, ast.Name):
            note_binding(node.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                note_binding(alias.asname or alias.name.split('.')[0])
                shadowed_old.add(alias.asname or alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != '*':
                    note_binding(alias.asname or alias.name)
                    shadowed_old.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                note_binding(name)
                shadowed_old.add(name)
        elif isinstance(node, ast.MatchAs):
            if node.name:
                note_binding(node.name)
                shadowed_old.add(node.name)
        elif isinstance(node, ast.MatchStar):
            if node.name:
                note_binding(node.name)
                shadowed_old.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            if node.rest:
                note_binding(node.rest)
                shadowed_old.add(node.rest)
        elif isinstance(node, ast.comprehension):
            for sub in ast.walk(node.target):
                if isinstance(sub, ast.Name):
                    note_binding(sub.id)
                    shadowed_old.add(sub.id)
    # Any name stored (or deleted) inside a function body shadows the
    # top-level name there: assignments, for/with targets, walrus bindings,
    # comprehension targets, augmented targets, and `del` all land here as
    # ast.Name nodes in Store/Del context, whatever syntax produced them.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
                    note_binding(sub.id)
                    shadowed_old.add(sub.id)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            top_level.add(node.name)
    return top_level, bound_new_names, shadowed_old


class _Renamer(ast.NodeTransformer):
    def __init__(self, old, new, top_level_ids, in_all_ids=()):
        self.old = old
        self.new = new
        self.top_level_ids = top_level_ids
        self.in_all_ids = set(in_all_ids)
        self._word = re.compile(r'\b' + re.escape(old) + r'\b')

    def _rename_annotation_strings(self, node):
        # String annotations ("list[old]") are resolved by name at runtime
        # (get_type_hints), so their text must follow the rename.
        if node is None:
            return
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                sub.value = self._word.sub(self.new, sub.value)

    def visit_FunctionDef(self, node):
        if id(node) in self.top_level_ids:
            node.name = self.new
        arguments = list(node.args.posonlyargs) + list(node.args.args) \
            + list(node.args.kwonlyargs)
        if node.args.vararg:
            arguments.append(node.args.vararg)
        if node.args.kwarg:
            arguments.append(node.args.kwarg)
        for argument in arguments:
            self._rename_annotation_strings(argument.annotation)
        self._rename_annotation_strings(node.returns)
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        return self.generic_visit(node)

    def visit_AnnAssign(self, node):
        self._rename_annotation_strings(node.annotation)
        return self.generic_visit(node)

    def visit_Assign(self, node):
        if id(node) in self.in_all_ids:
            for sub in ast.walk(node.value):
                if isinstance(sub, ast.Constant) and sub.value == self.old:
                    sub.value = self.new
        return self.generic_visit(node)

    def visit_ClassDef(self, node):
        if id(node) in self.top_level_ids:
            node.name = self.new
        return self.generic_visit(node)

    def visit_Name(self, node):
        if node.id == self.old:
            node.id = self.new
        return node


def rename_top_level(source, old, new):
    """Return ``source`` with top-level ``old`` renamed to ``new`` (safe subset)."""
    _check_name(old, 'old name')
    _check_name(new, 'new name')
    if old == new:
        raise ValueError('New name must differ from the old name.')
    if not isinstance(source, str) or len(source.encode('utf-8', 'replace')) > MAX_SOURCE_BYTES:
        raise ValueError('Refactoring source must be text within the size limit.')
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError('Cannot refactor unparseable source: %s' % exc) from exc
    top_level, bound, shadowed = _collect(tree)
    if old not in top_level:
        raise ValueError('No top-level function or class named %r.' % old)
    if new in bound:
        raise ValueError('Name %r is already used in this module; refusing ambiguous rename.' % new)
    if old in shadowed:
        raise ValueError('Name %r is bound in a nested scope; rename it manually.' % old)
    top_level_ids = {id(node) for node in tree.body
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                     and node.name == old}
    in_all_ids = {id(node) for node in tree.body
                  if isinstance(node, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == '__all__' for t in node.targets)}
    renamed = _Renamer(old, new, top_level_ids, in_all_ids).visit(tree)
    ast.fix_missing_locations(renamed)
    try:
        return ast.unparse(renamed) + '\n'
    except (ValueError, RecursionError) as exc:
        raise ValueError('Cannot render the refactored source: %s' % exc) from exc
