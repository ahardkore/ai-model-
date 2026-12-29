"""Jupyter notebook (.ipynb / nbformat 4) generation (foundation audit #109).

``build_notebook`` renders markdown/code cells into a deterministic
nbformat-4 JSON document (sorted keys, fixed indentation, sequential
cell ids); ``write_notebook`` writes mode 0600. Cells are data, never
executed by Grove — execution belongs to the owner's own Jupyter.
Outputs/execution counts are never fabricated: code cells get empty
``outputs`` and ``execution_count: null``.
"""
import hashlib
import json
import os
from pathlib import Path

MAX_CELLS = 500
MAX_CELL_CHARS = 100_000
MAX_TOTAL_CHARS = 1_000_000
_CELL_TYPES = ('markdown', 'code')

_METADATA = {
    'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'},
    'language_info': {'name': 'python'},
}


def build_notebook(cells):
    """Build nbformat-4 JSON text from markdown/code cell dicts.

    A bare string cell means a markdown cell. Returns the JSON string.
    """
    if isinstance(cells, str) or not isinstance(cells, (list, tuple)):
        raise ValueError('Notebook cells must be a list.')
    if not 1 <= len(cells) <= MAX_CELLS:
        raise ValueError('A notebook needs 1 to %d cells.' % MAX_CELLS)
    total = 0
    rendered = []
    for index, cell in enumerate(cells):
        if isinstance(cell, str):
            cell = {'type': 'markdown', 'source': cell}
        if not isinstance(cell, dict):
            raise ValueError('Each notebook cell must be an object or a string.')
        kind = cell.get('type', 'markdown')
        source = cell.get('source', '')
        if kind not in _CELL_TYPES:
            raise ValueError("Cell type must be 'markdown' or 'code'.")
        if not isinstance(source, str):
            raise ValueError('Cell source must be a string.')
        if len(source) > MAX_CELL_CHARS:
            raise ValueError('Cell source exceeds the per-cell limit.')
        total += len(source)
        if total > MAX_TOTAL_CHARS:
            raise ValueError('Notebook sources exceed the total size limit.')
        entry = dict(cell_type=kind, id='cell-%04d' % index, metadata={},
                     source=source)
        if kind == 'code':
            entry['execution_count'] = None
            entry['outputs'] = []
        rendered.append(entry)
    notebook = dict(cells=rendered, metadata=_METADATA,
                    nbformat=4, nbformat_minor=5)
    return json.dumps(notebook, ensure_ascii=False, indent=1, sort_keys=True) + '\n'


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_notebook(path, cells):
    """Write a notebook to path (mode 0600) and return its record."""
    text = build_notebook(cells)
    data = text.encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), cells=len(cells))
