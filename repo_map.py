"""Compact symbol maps of selected files for small-context coding drafters.

Aider-style repo map, stdlib only: for each selected file, list its
top-level definitions (signatures for Python via ``ast``, common
declaration patterns for other languages) so a small model can navigate
large targets without spending its whole context on full-file dumps.
Built from in-memory contents (the drafters already hold name -> text
dicts), deterministic, and hard-bounded.
"""
import ast
import re

_MAX_LINE = 160

_TEXT_PATTERNS = (
    re.compile(r'^(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)'),
    re.compile(r'^(?:export\s+)?(?:class|interface|type|enum|struct|trait)\s+([A-Za-z_$][\w$]*)'),
    re.compile(r'^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*='),
    re.compile(r'^func\s+(?:\([^)]*\)\s+)?([A-Za-z_]\w*)'),
    re.compile(r'^(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)'),
    re.compile(r'^(?:public|private|protected)\s+(?:static\s+|final\s+|abstract\s+|override\s+|synchronized\s+)*'
               r'(?:[\w<>\[\], ?]+\s+)+([A-Za-z_]\w*)\s*\('),
    re.compile(r'^\s*def\s+([A-Za-z_]\w*)'),
)


def _signature(node):
    """`name(arg, ...)` for a function node, ignoring defaults/annotations."""
    parts = [arg.arg for arg in node.args.posonlyargs + node.args.args]
    if node.args.vararg:
        parts.append('*' + node.args.vararg.arg)
    if node.args.kwarg:
        parts.append('**' + node.args.kwarg.arg)
    prefix = 'async def' if isinstance(node, ast.AsyncFunctionDef) else 'def'
    return ('%s %s(%s)' % (prefix, node.name, ', '.join(parts)))[:_MAX_LINE]


def _py_symbols(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return _text_symbols(text)
    lines = []
    constants = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines.append(_signature(node))
        elif isinstance(node, ast.ClassDef):
            lines.append(('class %s:' % node.name)[:_MAX_LINE])
            methods = [sub for sub in node.body
                       if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and (sub.name == '__init__' or not sub.name.startswith('_'))]
            for method in methods[:12]:
                lines.append('    ' + _signature(method))
            if len(methods) > 12:
                lines.append('    ... %d more methods' % (len(methods) - 12))
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if constants < 8:
                lines.append('%s = ...' % node.targets[0].id)
                constants += 1
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if constants < 8:
                lines.append('%s: ...' % node.target.id)
                constants += 1
    return lines


def _text_symbols(text):
    lines = []
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(('#', '//', '*')):
            continue
        for pattern in _TEXT_PATTERNS:
            match = pattern.match(line)
            if match and match.group(1) not in seen:
                seen.add(match.group(1))
                lines.append(match.group(1) + ('()' if '(' not in match.group(0) else ''))
                break
    return lines


def file_map(name, text, max_lines=24):
    """One bounded section: `path (N lines)` plus symbol lines."""
    if not isinstance(text, str):
        return ''
    symbols = _py_symbols(text) if str(name).endswith('.py') else _text_symbols(text)
    header = '%s (%d lines)' % (name, text.count('\n') + 1)
    body = symbols[:max_lines]
    if len(symbols) > max_lines:
        body.append('... %d more symbols' % (len(symbols) - max_lines))
    return '\n'.join([header] + body)


def repo_map(files, max_chars=6000):
    """Bounded map for a name -> text mapping; '' when nothing maps."""
    if not isinstance(files, dict) or not files:
        return ''
    sections = []
    for name in sorted(files):
        section = file_map(name, files[name])
        if section:
            sections.append(section)
    joined = '\n'.join(sections)
    if len(joined) > max_chars:
        cut = joined.rfind('\n', 0, max_chars)
        joined = (joined[:cut] if cut > 0 else joined[:max_chars]) + '\n... map truncated'
    return joined
