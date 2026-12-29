"""Documentation generation from Python source (foundation audit #37).

``build_doc_markdown`` renders a bounded API reference from a module's
AST: module docstring, then each top-level function/class with its
signature (``ast.unparse``), decorators, and docstring; class methods
follow their class. This is stdlib-AST documentation of the *shape* of
code — it complements, and does not replace, the model-written prose of
the ``codeExplain`` action. Output is deterministic Markdown data.
"""
import ast
import hashlib
import os
from pathlib import Path

MAX_SOURCE_BYTES = 256 * 1024
MAX_SYMBOLS = 500
MAX_DOCSTRING_CHARS = 4000


def _clean_label(text):
    return ' '.join(str(text).splitlines()).strip() or 'module.py'


def _docstring(node):
    doc = ast.get_docstring(node)
    if not doc:
        return '_(no docstring)_'
    if len(doc) > MAX_DOCSTRING_CHARS:
        doc = doc[:MAX_DOCSTRING_CHARS] + '\n…'
    return doc


def _signature(node):
    prefix = 'async ' if isinstance(node, ast.AsyncFunctionDef) else ''
    try:
        rendered = '%s%s(%s)' % (prefix, node.name, ast.unparse(node.args))
    except (ValueError, RecursionError):
        rendered = '%s%s(…)' % (prefix, node.name)
    if node.returns is not None:
        try:
            rendered += ' -> ' + ast.unparse(node.returns)
        except (ValueError, RecursionError):
            pass
    return rendered


def _decorators(node):
    names = []
    for decorator in node.decorator_list:
        try:
            names.append(ast.unparse(decorator))
        except (ValueError, RecursionError):
            continue
    return names


def _append_function(out, node, level):
    for decorator in _decorators(node):
        out.append('%s@%s' % ('  ' * level, decorator))
    out.append('%s`%s`' % ('  ' * level, _signature(node)))
    out.append('')
    out.append(_docstring(node))
    out.append('')


def build_doc_markdown(source, filename='module.py'):
    """Render Markdown API documentation for one Python module."""
    if not isinstance(source, str):
        raise ValueError('Documentation source must be text.')
    if len(source.encode('utf-8', 'replace')) > MAX_SOURCE_BYTES:
        raise ValueError('Documentation source exceeds the size limit.')
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError('Cannot document unparseable source: %s' % exc) from exc
    out = ['# %s' % _clean_label(filename), '']
    module_doc = ast.get_docstring(tree)
    if module_doc:
        out.append(module_doc[:MAX_DOCSTRING_CHARS])
        out.append('')
    symbols = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols += 1
            if symbols > MAX_SYMBOLS:
                raise ValueError('Module has too many top-level symbols to document.')
            out.append('## %s' % node.name)
            out.append('')
            _append_function(out, node, 0)
        elif isinstance(node, ast.ClassDef):
            symbols += 1
            if symbols > MAX_SYMBOLS:
                raise ValueError('Module has too many top-level symbols to document.')
            bases = ''
            if node.bases:
                try:
                    bases = '(%s)' % ', '.join(ast.unparse(base) for base in node.bases)
                except (ValueError, RecursionError):
                    bases = '(…)'
            out.append('## %s%s' % (node.name, bases))
            out.append('')
            for decorator in _decorators(node):
                out.append('@%s' % decorator)
            if node.decorator_list:
                out.append('')
            out.append(_docstring(node))
            out.append('')
            methods = [child for child in node.body
                       if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if methods:
                out.append('### Methods')
                out.append('')
                for method in methods:
                    _append_function(out, method, 0)
        # Imports, assignments, and other statements are not API surface here.
    if symbols == 0:
        out.append('_No top-level functions or classes found._')
        out.append('')
    return '\n'.join(out)


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_doc(path, source, filename='module.py'):
    """Write Markdown documentation to path (mode 0600); return its record."""
    text = build_doc_markdown(source, filename)
    data = text.encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest())
