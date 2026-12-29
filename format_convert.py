"""Multi-format conversion pipeline (foundation audit #119).

``convert`` routes text (or JSON text for the structured formats) through
the existing generators — PDF, DOCX, EPUB, ODT, HTML-from-Markdown, PPTX,
XLSX, PNG, WAV, notebook, or plain text — returning ``(bytes, suffix)``
so callers never map formats to file extensions themselves. Each target
keeps its generator's validation and caps; malformed JSON for structured
targets is a ``ValueError``, never a silently wrong file. This composes
the tranche 1–8 artifact writers into one owner-invoked pipeline;
conversions *into* text from existing documents remain the books/research
import side.
"""
import hashlib
import json
import os
from pathlib import Path

MAX_TEXT_CHARS = 1_000_000
FORMATS = ('pdf', 'docx', 'epub', 'odt', 'html', 'pptx', 'xlsx',
           'png', 'wav', 'ipynb', 'txt')


def _json_text(text, what):
    try:
        return json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError('%s must be JSON text for this format.' % what) from exc


def convert(text, target, *, title='Grove document'):
    """Convert ``text`` to ``target`` format; returns (bytes, suffix)."""
    if not isinstance(text, str):
        raise ValueError('Conversion input must be text.')
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError('Conversion input exceeds the size limit.')
    if target not in FORMATS:
        raise ValueError('Target format must be one of: %s.' % ', '.join(FORMATS))
    if not isinstance(title, str):
        raise ValueError('Title must be text.')
    if target == 'txt':
        return text.encode('utf-8'), '.txt'
    if target == 'pdf':
        import pdfgen
        return pdfgen.build_pdf(text, title), '.pdf'
    if target == 'docx':
        import docxgen
        return docxgen.build_docx(text, title), '.docx'
    if target == 'epub':
        import epubgen
        return epubgen.build_epub(text, title), '.epub'
    if target == 'odt':
        import odtgen
        return odtgen.build_odt(text, title), '.odt'
    if target == 'html':
        import mdhtml
        return mdhtml.build_html(text, title).encode('utf-8'), '.html'
    if target == 'pptx':
        import pptxgen
        return pptxgen.build_pptx(_json_text(text, 'Slides')), '.pptx'
    if target == 'xlsx':
        import xlsxgen
        return xlsxgen.build_xlsx(_json_text(text, 'Spreadsheet rows')), '.xlsx'
    if target == 'png':
        import pnggen
        return pnggen.pattern_png(_json_text(text, 'Image spec')), '.png'
    if target == 'wav':
        import wavgen
        return wavgen.build_wav(_json_text(text, 'Notes')), '.wav'
    import nbgen
    return nbgen.build_notebook(_json_text(text, 'Notebook cells')).encode('utf-8'), '.ipynb'


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_data(path, data):
    """Write converted bytes to path (mode 0600) and return the record."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError('Converted data must be bytes.')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,bytes(data))
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(bytes(data)).hexdigest())


def write_convert(path, text, target, *, title='Grove document'):
    """Convert and write in one step; the record gains format/suffix."""
    data, suffix = convert(text, target, title=title)
    record = write_data(path, data)
    record['format'] = target
    record['suffix'] = suffix
    return record
