"""Minimal ODF text (.odt) generation (foundation audit #102).

``build_odt`` packs text lines into a valid ODF text archive — a stored
``mimetype`` first (ODF requirement), then ``META-INF/manifest.xml``,
``meta.xml`` (title), and ``content.xml`` — using only ``zipfile``;
entries carry a fixed 1980 timestamp so output is deterministic. Lines
starting with ``# ``/``## `` become level-1/2 headings. ``write_odt``
writes mode 0600. Documents are data, never executed; styling beyond
default paragraph/heading styles is out of scope.
"""
import hashlib
import io
import os
from pathlib import Path
import zipfile

MAX_TEXT_CHARS = 1_000_000
MAX_PARAGRAPHS = 5000
_STAMP = (1980, 1, 1, 0, 0, 0)
_MIMETYPE = b'application/vnd.oasis.opendocument.text'

_MANIFEST = ('<?xml version="1.0" encoding="UTF-8"?>\n'
    '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"'
    ' manifest:version="1.2">'
    '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
    '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
    '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
    '</manifest:manifest>')


def _clean(text):
    # XML 1.0 cannot represent most control characters, lone surrogates, or
    # the U+xFFFE/U+xFFFF noncharacters; replace them so markup always parses.
    def _valid(char):
        code = ord(char)
        return char in '\t\n\r' or (0x20 <= code and not 0xD800 <= code <= 0xDFFF
                                       and code & 0xFFFE != 0xFFFE)
    return ''.join(char if _valid(char) else '?' for char in str(text))


def _escape(text):
    return _clean(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _paragraphs(text):
    if not isinstance(text, str):
        raise ValueError('Document text must be a string.')
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError('Document text exceeds the size limit.')
    lines = text.splitlines()
    if len(lines) > MAX_PARAGRAPHS:
        raise ValueError('Document has too many paragraphs.')
    out = []
    for line in lines:
        if line.startswith('## '):
            out.append('<text:h text:outline-level="2">%s</text:h>' % _escape(line[3:]))
        elif line.startswith('# '):
            out.append('<text:h text:outline-level="1">%s</text:h>' % _escape(line[2:]))
        elif line.strip():
            out.append('<text:p>%s</text:p>' % _escape(line))
        else:
            out.append('<text:p/>')
    return out


def _meta(title):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-meta'
        ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<office:meta><dc:title>%s</dc:title>'
        '<meta:generator>Grove</meta:generator></office:meta>'
        '</office:document-meta>') % _escape(str(title or 'Grove document'))


def build_odt(text, title='Grove document'):
    """Build ODT bytes from text lines (fixed 1980 stamps; deterministic)."""
    paragraphs = _paragraphs(text)
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content'
        ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
        ' office:version="1.2"><office:body><office:text>'
        + ''.join(paragraphs) +
        '</office:text></office:body></office:document-content>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo('mimetype', date_time=_STAMP)
        info.compress_type = zipfile.ZIP_STORED  # ODF requires stored, first
        archive.writestr(info, _MIMETYPE)
        for name, body in (('META-INF/manifest.xml', _MANIFEST),
                           ('meta.xml', _meta(title)),
                           ('content.xml', content)):
            info = zipfile.ZipInfo(name, date_time=_STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, body.encode('utf-8'))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_odt(path, text, title='Grove document'):
    """Write an ODT to path (mode 0600) and return its record."""
    data = build_odt(text, title)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    paragraphs = len(text.splitlines()) if isinstance(text, str) else 0
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), paragraphs=paragraphs)
