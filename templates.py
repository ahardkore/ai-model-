"""Safe mini template renderer (foundation audit #120).

``render`` substitutes ``{{key}}`` and dotted ``{{user.name}}``
placeholders from a dict of plain values — dict traversal only, no
attribute access, no calls, no indexing — which is the entire safety
model: templates can never execute or reach anything beyond the values
handed in. A missing key is an error (strict), malformed placeholders
are an error, and the ``|html`` filter (or ``escape_html=True``)
HTML-escapes substituted values. This is intentionally far weaker than
Jinja-class engines; strong typing/tooling around templates remains
out of scope.
"""
import hashlib
import os
from pathlib import Path
import re

MAX_TEMPLATE_CHARS = 1_000_000
MAX_VALUES = 200
_PLACEHOLDER = re.compile(
    r'\{\{\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*(?:\|\s*(html)\s*)?\}\}')


def _escape(text):
    return (text.replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;')
            .replace("'", '&#x27;'))


def _lookup(values, key):
    current = values
    for part in key.split('.'):
        if not isinstance(current, dict) or part not in current:
            raise ValueError('Missing template value: %s' % key)
        current = current[part]
    if current is None:
        return ''
    if isinstance(current, bool):
        return 'true' if current else 'false'
    if isinstance(current, (str, int, float)):
        return str(current)
    raise ValueError('Template value %s must be a scalar (str/int/float/bool/None).' % key)


def render(template, values, *, escape_html=False):
    """Render ``template`` with ``values``; returns (text, substitutions)."""
    if not isinstance(template, str):
        raise ValueError('Template must be text.')
    if len(template) > MAX_TEMPLATE_CHARS:
        raise ValueError('Template exceeds the size limit.')
    if not isinstance(values, dict) or len(values) > MAX_VALUES:
        raise ValueError('Template values must be an object of at most %d keys.' % MAX_VALUES)
    for key in values:
        if not isinstance(key, str):
            raise ValueError('Template value keys must be strings.')
    matches = list(_PLACEHOLDER.finditer(template))
    if template.count('{{') != len(matches):
        raise ValueError('Malformed template placeholder.')
    out = []
    pos = 0
    for match in matches:
        out.append(template[pos:match.start()])
        rendered = _lookup(values, match.group(1))
        if match.group(2) == 'html' or escape_html:
            rendered = _escape(rendered)
        out.append(rendered)
        pos = match.end()
    out.append(template[pos:])
    return ''.join(out), len(matches)


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_template(path, template, values, *, escape_html=False):
    """Render and write to path (mode 0600); return the record."""
    text, count = render(template, values, escape_html=escape_html)
    data = text.encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), substitutions=count)
