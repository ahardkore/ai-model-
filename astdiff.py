"""Semantic (AST-level) diff summary for Python sources (foundation audit #48).

``summarize`` compares two module versions by qualified name: functions
and classes added/removed/changed (changed = same qualified name with a
different AST fingerprint, ignoring line/column attributes), plus import
additions/removals. This complements the textual diffs of the proposal
review flow with a shape-level summary ("``Config.load`` changed,
``legacy_parse`` removed") for review notes and audit logs. Stdlib AST
only; both inputs must parse.
"""
import ast
import hashlib

MAX_SYMBOLS = 2000


def _fingerprint(node):
    return hashlib.sha256(ast.dump(node).encode('utf-8')).hexdigest()


def _symbols(source):
    if not isinstance(source, str):
        raise ValueError('Semantic diff needs source text.')
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError('Cannot summarize unparseable source: %s' % exc) from exc
    functions = {}
    classes = {}
    imports = set()

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = '.'.join(scope + [child.name])
                functions[name] = _fingerprint(child)
                visit(child, scope + [child.name])
            elif isinstance(child, ast.ClassDef):
                name = '.'.join(scope + [child.name])
                classes[name] = _fingerprint(child)
                visit(child, scope + [child.name])
            elif isinstance(child, ast.Import):
                for alias in child.names:
                    imports.add(alias.name)
            elif isinstance(child, ast.ImportFrom):
                module = ('.' * child.level) + (child.module or '')
                for alias in child.names:
                    imports.add('%s.%s' % (module, alias.name) if module else alias.name)
            else:
                visit(child, scope)

    visit(tree, [])
    if len(functions) + len(classes) > MAX_SYMBOLS:
        raise ValueError('Source has too many symbols to summarize.')
    return functions, classes, imports


def _compare(before, after):
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(name for name in set(before) & set(after)
                     if before[name] != after[name])
    return added, removed, changed


def summarize(before, after):
    """Semantic diff of two Python sources (added/removed/changed symbols)."""
    before_f, before_c, before_i = _symbols(before)
    after_f, after_c, after_i = _symbols(after)
    added_f, removed_f, changed_f = _compare(before_f, after_f)
    added_c, removed_c, changed_c = _compare(before_c, after_c)
    return dict(
        added_functions=added_f, removed_functions=removed_f,
        changed_functions=changed_f,
        added_classes=added_c, removed_classes=removed_c,
        changed_classes=changed_c,
        imports_added=sorted(after_i - before_i),
        imports_removed=sorted(before_i - after_i))


def format_summary(summary):
    """Render a ``summarize`` result as short human-readable lines."""
    lines = []
    for key, label in (('added_functions', 'added function'),
                       ('removed_functions', 'removed function'),
                       ('changed_functions', 'changed function'),
                       ('added_classes', 'added class'),
                       ('removed_classes', 'removed class'),
                       ('changed_classes', 'changed class'),
                       ('imports_added', 'added import'),
                       ('imports_removed', 'removed import')):
        for name in summary.get(key, []):
            lines.append('%s: %s' % (label, name))
    return lines or ['No semantic changes.']
