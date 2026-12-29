"""Minimal dependency-free PDF generation (text documents).

Grove could *read* PDFs (research extraction, book import, signature
detection) but not *write* them. This module is the generation floor: a
pure-Python writer producing valid, uncompressed PDF 1.4 text documents
with a correct cross-reference table — enough for reports and artifacts
a model or report builder wants to hand the owner. It deliberately
stays small: Helvetica only, Latin-1 text (non-Latin-1 becomes ``?``),
no images or compression. Richer layout (fonts, tables, PDF/A) belongs
behind owner-chosen libraries later; the audit roadmap tracks it as such.

Generated files are data, never executed. ``write_pdf`` writes mode 0600.
"""
import hashlib
import os
import textwrap
from pathlib import Path

MAX_TEXT_CHARS=1_000_000
_LINES_PER_PAGE=52
_WRAP_WIDTH=95


def _escape(text):
    text=str(text).encode('latin-1','replace').decode('latin-1')
    return text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')


def _paginate(pages):
    lines=[]
    for page in pages:
        for raw in str(page).splitlines() or ['']:
            wrapped=textwrap.wrap(raw,width=_WRAP_WIDTH,break_long_words=True,
                                  break_on_hyphens=False)
            lines.extend(wrapped or [''])
    chunks=[lines[index:index+_LINES_PER_PAGE]
            for index in range(0,len(lines),_LINES_PER_PAGE)]
    return chunks or [['']]


def _build(pages,title):
    chunks=_paginate(pages)
    page_ids=[5+2*index for index in range(len(chunks))]
    kids=' '.join(str(page_id)+' 0 R' for page_id in page_ids)
    objects=[
        b'<< /Type /Catalog /Pages 2 0 R >>',
        ('<< /Type /Pages /Kids ['+kids+f'] /Count {len(chunks)} >>').encode('ascii'),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        ('<< /Title ('+_escape(str(title)[:120])+') >>').encode('latin-1'),
    ]
    for index,chunk in enumerate(chunks):
        stream_lines=['BT','/F1 11 Tf','14 TL','50 742 Td']
        for line in chunk:
            stream_lines.append('('+_escape(line)+') Tj')
            stream_lines.append('T*')
        stream=('\n'.join(stream_lines)+'\nET').encode('latin-1')
        objects.append((f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
                        f'/Contents {page_ids[index]+1} 0 R '
                        f'/Resources << /Font << /F1 3 0 R >> >> >>').encode('ascii'))
        objects.append(b'<< /Length '+str(len(stream)).encode('ascii')+b' >>\nstream\n'+stream+b'\nendstream')
    output=bytearray(b'%PDF-1.4\n')
    offsets=[]
    for number,obj in enumerate(objects,1):
        offsets.append(len(output))
        output+=str(number).encode('ascii')+b' 0 obj\n'+obj+b'\nendobj\n'
    xref=len(output)
    total=len(objects)+1
    output+=f'xref\n0 {total}\n'.encode('ascii')
    output+=b'0000000000 65535 f \n'
    for offset in offsets:
        output+=f'{offset:010d} 00000 n \n'.encode('ascii')
    output+=(f'trailer\n<< /Size {total} /Root 1 0 R /Info 4 0 R >>\n'
             f'startxref\n{xref}\n%%EOF\n').encode('ascii')
    return bytes(output),len(chunks)


def build_pdf(pages,title='Grove document'):
    """Build a complete PDF document (bytes) from text pages."""
    if isinstance(pages,str):
        pages=[pages]
    if not isinstance(pages,(list,tuple)) or not pages:
        raise ValueError('A PDF needs at least one page of text.')
    if any(not isinstance(page,str) for page in pages):
        raise ValueError('PDF pages must be text.')
    if sum(len(page) for page in pages)>MAX_TEXT_CHARS:
        raise ValueError('PDF text exceeds the 1,000,000 character limit.')
    data,_count=_build(list(pages),title)
    return data


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_pdf(path,pages,title='Grove document'):
    """Write a generated PDF to path (mode 0600) and return its record."""
    data=build_pdf(pages,title)
    count=len(_paginate([pages] if isinstance(pages,str) else list(pages)))
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name,size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),pages=count)
