"""Minimal DOCX (OOXML) text generation (foundation audit #102).

``build_docx`` packs a title paragraph and text lines into a valid
three-part DOCX archive ([Content_Types].xml, _rels/.rels,
word/document.xml) using only ``zipfile``; entries carry a fixed 1980
timestamp so output is deterministic. ``write_docx`` writes mode 0600.
Documents are data, never executed. This covers plain text documents;
XLSX/PPTX/ODF generation remains absent (see docs/FOUNDATION_AUDIT.md).
"""
import hashlib
import io
import os
from pathlib import Path
import zipfile

MAX_TEXT_CHARS=1_000_000
MAX_PARAGRAPHS=5000
_STAMP=(1980,1,1,0,0,0)

_CONTENT_TYPES='''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'''

_RELS='''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'''



def _clean(text):
    # XML 1.0 cannot represent most control characters, lone surrogates, or
    # the U+xFFFE/U+xFFFF noncharacters; replace them so markup always parses.
    def _valid(char):
        code = ord(char)
        return char in '\t\n\r' or (0x20 <= code and not 0xD800 <= code <= 0xDFFF
                                       and code & 0xFFFE != 0xFFFE)
    return ''.join(char if _valid(char) else '?' for char in str(text))


def _escape(text):
    return _clean(text).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')


def _paragraphs(text,title):
    if not isinstance(text,str):
        raise ValueError('Document text must be a string.')
    if len(text)>MAX_TEXT_CHARS:
        raise ValueError('Document text exceeds the size limit.')
    lines=text.splitlines()
    if len(lines)>MAX_PARAGRAPHS:
        raise ValueError('Document has too many paragraphs.')
    out=[]
    heading=_escape(str(title or 'Grove document'))
    out.append('<w:p><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % heading)
    for line in lines:
        if line.strip():
            out.append('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % _escape(line))
        else:
            out.append('<w:p/>')
    return out


def build_docx(text,title='Grove document'):
    """Build DOCX bytes from text lines with a bold title paragraph."""
    paragraphs=_paragraphs(text,title)
    document=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
              + ''.join(paragraphs) + '<w:sectPr/></w:body></w:document>')
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,content in (('[Content_Types].xml',_CONTENT_TYPES),
                             ('_rels/.rels',_RELS),
                             ('word/document.xml',document)):
            info=zipfile.ZipInfo(name,date_time=_STAMP)
            info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,content.encode('utf-8'))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_docx(path,text,title='Grove document'):
    """Write a DOCX to path (mode 0600) and return its record."""
    data=build_docx(text,title)
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name,size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                paragraphs=len(_paragraphs(text,title)))
