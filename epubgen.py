"""Minimal EPUB3 book generation (foundation audit #114).

``build_epub`` packs text into a valid EPUB archive: ``mimetype`` first
and stored uncompressed (as the format requires), then container, OPF
package, navigation document, and one XHTML chapter per ``# Heading``
section of the input. Entries carry a fixed 1980 timestamp so output is
deterministic. ``write_epub`` writes mode 0600. Books are data, never
executed. Plain-text in, structured book out; images and styling are
deliberately out of scope.
"""
import hashlib
import io
import os
from pathlib import Path
import zipfile

MAX_TEXT_CHARS = 1_000_000
MAX_CHAPTERS = 200
_STAMP = (1980, 1, 1, 0, 0, 0)

_CONTAINER = '''<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''


def _clean(text):
    # XML 1.0 cannot represent most control characters, lone surrogates, or
    # the U+xFFFE/U+xFFFF noncharacters; replace them so markup always parses.
    def _valid(char):
        code = ord(char)
        return char in '\t\n\r' or (0x20 <= code and not 0xD800 <= code <= 0xDFFF
                                    and code & 0xFFFE != 0xFFFE)
    return ''.join(char if _valid(char) else '?' for char in str(text))


def _escape(text):
    return (_clean(text).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def _chapters(text, title):
    if not isinstance(text, str):
        raise ValueError('Book text must be a string.')
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError('Book text exceeds the size limit.')
    chapters = []
    current_title = None
    current_lines = []

    def flush():
        body = '\n'.join(current_lines).strip()
        if current_title is not None or body:
            chapters.append((current_title or 'Text', body))

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('# '):
            flush()
            current_title = stripped[2:].strip()[:200] or 'Chapter'
            current_lines = []
        else:
            current_lines.append(line)
    flush()
    if len(chapters) > MAX_CHAPTERS:
        raise ValueError('Book exceeds the chapter limit.')
    if not chapters:
        chapters = [(str(title or 'Grove book')[:200], '')]
    return chapters


def _chapter_xhtml(title, body):
    paragraphs = []
    for block in body.split('\n\n'):
        block = block.strip()
        if block:
            paragraphs.append('<p>%s</p>' % _escape(block).replace('\n', '<br/>'))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>%s</title></head>'
            '<body><h1>%s</h1>%s</body></html>'
            % (_escape(title), _escape(title), ''.join(paragraphs)))


def _opf(title, author, chapters):
    manifest = ''.join(
        '<item id="chapter-%d" href="ch%d.xhtml" media-type="application/xhtml+xml"/>'
        % (index, index)
        for index in range(1, len(chapters) + 1))
    spine = ''.join('<itemref idref="chapter-%d"/>' % index
                    for index in range(1, len(chapters) + 1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:identifier id="bookid">grove-book</dc:identifier>'
            '<dc:title>%s</dc:title><dc:creator>%s</dc:creator><dc:language>en</dc:language>'
            '<meta property="dcterms:modified">1980-01-01T00:00:00Z</meta></metadata>'
            '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>%s</manifest>'
            '<spine>%s</spine></package>'
            % (_escape(title), _escape(author), manifest, spine))


def _nav(title, chapters):
    items = ''.join('<li><a href="ch%d.xhtml">%s</a></li>' % (index, _escape(name))
                    for index, (name, _body) in enumerate(chapters, start=1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            '<head><title>%s</title></head><body><nav epub:type="toc"><ol>%s</ol></nav></body></html>'
            % (_escape(title), items))


def build_epub(text, title='Grove book', author='Grove'):
    """Build EPUB bytes from '# Heading'-sectioned text."""
    clean_title = str(title or 'Grove book')[:200]
    chapters = _chapters(text, clean_title)
    parts = [('mimetype', 'application/epub+zip', zipfile.ZIP_STORED),
             ('META-INF/container.xml', _CONTAINER, zipfile.ZIP_DEFLATED),
             ('OEBPS/content.opf', _opf(clean_title, author, chapters), zipfile.ZIP_DEFLATED),
             ('OEBPS/nav.xhtml', _nav(clean_title, chapters), zipfile.ZIP_DEFLATED)]
    for index, (name, body) in enumerate(chapters, start=1):
        parts.append(('OEBPS/ch%d.xhtml' % index, _chapter_xhtml(name, body), zipfile.ZIP_DEFLATED))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content, compression in parts:
            info = zipfile.ZipInfo(name, date_time=_STAMP)
            info.compress_type = compression
            archive.writestr(info, content.encode('utf-8'))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_epub(path, text, title='Grove book', author='Grove'):
    """Write an EPUB book to path (mode 0600) and return its record."""
    data = build_epub(text, title, author)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                chapters=len(_chapters(text, title)))
