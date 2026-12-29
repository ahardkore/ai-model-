"""Minimal XLSX (SpreadsheetML) generation (foundation audit #102).

``build_xlsx`` packs rows of cells into a valid five-part workbook
(content types, package rels, workbook, sheet) with inline strings —
no shared-strings table needed at this scale. Entries carry a fixed
1980 timestamp so output is deterministic. ``write_xlsx`` writes mode
0600. Spreadsheets are data, never executed. Cells are
str/int/float/bool/None only; floats must be finite.
"""
import hashlib
import io
import math
import os
from pathlib import Path
import zipfile

MAX_ROWS = 5000
MAX_COLS = 64
MAX_STRING_CHARS = 32767
_STAMP = (1980, 1, 1, 0, 0, 0)

_CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'''

_PACKAGE_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'''

_WORKBOOK = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'''

_WORKBOOK_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'''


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


def _column(index):
    # 0-based column index -> spreadsheet letters (A, B, ..., Z, AA, ...).
    letters = ''
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _checked_rows(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError('Sheet data must be a nonempty array of rows.')
    if len(rows) > MAX_ROWS:
        raise ValueError('Sheet exceeds the row limit.')
    checked = []
    for row in rows:
        if not isinstance(row, list):
            raise ValueError('Each sheet row must be an array of cells.')
        if len(row) > MAX_COLS:
            raise ValueError('Sheet exceeds the column limit.')
        cells = []
        for cell in row:
            if cell is None or isinstance(cell, bool):
                cells.append(cell)
            elif isinstance(cell, int):
                cells.append(cell)
            elif isinstance(cell, float):
                if not math.isfinite(cell):
                    raise ValueError('Sheet numbers must be finite.')
                cells.append(cell)
            elif isinstance(cell, str):
                if len(cell) > MAX_STRING_CHARS:
                    raise ValueError('Sheet text cells are too long.')
                cells.append(cell)
            else:
                raise ValueError('Sheet cells must be text, numbers, booleans, or empty.')
        checked.append(cells)
    return checked


def _sheet_xml(rows):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    for row_index, row in enumerate(rows, start=1):
        out.append('<row r="%d">' % row_index)
        for col_index, cell in enumerate(row):
            if cell is None:
                continue
            ref = '%s%d' % (_column(col_index), row_index)
            if isinstance(cell, bool):
                out.append('<c r="%s" t="b"><v>%d</v></c>' % (ref, 1 if cell else 0))
            elif isinstance(cell, str):
                out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                           % (ref, _escape(cell)))
            elif isinstance(cell, float):
                out.append('<c r="%s"><v>%s</v></c>' % (ref, repr(cell)))
            else:
                out.append('<c r="%s"><v>%d</v></c>' % (ref, cell))
        out.append('</row>')
    out.append('</sheetData></worksheet>')
    return ''.join(out)


def build_xlsx(rows):
    """Build XLSX bytes from rows of cells (str/int/float/bool/None)."""
    checked = _checked_rows(rows)
    parts = (('[Content_Types].xml', _CONTENT_TYPES),
             ('_rels/.rels', _PACKAGE_RELS),
             ('xl/workbook.xml', _WORKBOOK),
             ('xl/_rels/workbook.xml.rels', _WORKBOOK_RELS),
             ('xl/worksheets/sheet1.xml', _sheet_xml(checked)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts:
            info = zipfile.ZipInfo(name, date_time=_STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content.encode('utf-8'))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_xlsx(path, rows):
    """Write an XLSX workbook to path (mode 0600) and return its record."""
    checked = _checked_rows(rows)
    data = build_xlsx(checked)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                rows=len(checked),
                cells=sum(len(row) for row in checked))
