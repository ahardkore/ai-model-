"""Bounded Markdown → standalone HTML conversion (foundation audit #103).

A deliberately small, safe subset: ATX headings, paragraphs, fenced
code blocks, blockquotes, flat ul/ol lists, horizontal rules, and inline
code/bold/italic/links. Everything is HTML-escaped first — raw markup in
the source renders as text, never as HTML — and links are emitted only
for http/https/mailto/fragment/root-relative URLs (anything else renders
as its label text). This is a writing-workspace convenience (the same
input family ``pdfgen``/``docxgen`` already accept as text), not a
general Markdown engine: setext headings, nested lists, tables, and
images are out of scope and render as plain paragraphs.
"""
import hashlib
import os
from pathlib import Path
import re

MAX_TEXT_CHARS = 1_000_000
MAX_LINES = 10_000

_HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*$')
_HR = re.compile(r'^\s*([-*_])(\s*\1\s*){2,}$')
_UL = re.compile(r'^\s*[-*+]\s+(.*)$')
_OL = re.compile(r'^\s*\d+[.)]\s+(.*)$')
_QUOTE = re.compile(r'^\s*>\s?(.*)$')
_FENCE = re.compile(r'^\s*```\s*([A-Za-z0-9_+-]*)\s*$')
_INLINE = re.compile(
    r'`([^`\n]+)`'                       # code span
    r'|\*\*([^*]+)\*\*'                    # bold
    r'|\*([^*\n]+)\*'                      # italic
    r'|\[([^\]]+)\]\(([^)\s]+)\)')         # link


def _escape(text):
    return (text.replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def _link_allowed(url):
    if url.startswith(('http://', 'https://', 'mailto:', '#', '/')):
        return True
    return ':' not in url  # schemeless relative reference


def _inline(text):
    out = []
    pos = 0
    for match in _INLINE.finditer(text):
        out.append(_escape(text[pos:match.start()]))
        code, bold, italic, label, url = match.groups()
        if code is not None:
            out.append('<code>%s</code>' % _escape(code))
        elif bold is not None:
            out.append('<strong>%s</strong>' % _inline(bold))
        elif italic is not None:
            out.append('<em>%s</em>' % _inline(italic))
        elif _link_allowed(url):
            out.append('<a href="%s">%s</a>' % (_escape(url), _inline(label)))
        else:
            out.append(_inline(label))
        pos = match.end()
    out.append(_escape(text[pos:]))
    return ''.join(out)


def _render(text):
    if not isinstance(text, str):
        raise ValueError('Markdown text must be a string.')
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError('Markdown text exceeds the size limit.')
    lines = text.splitlines()
    if len(lines) > MAX_LINES:
        raise ValueError('Markdown text has too many lines.')
    out = []
    headings = 0
    paragraph = []
    list_kind = None
    list_items = []
    quote = []
    fence = None  # (language, [lines]) while inside a fenced block

    def flush_paragraph():
        if paragraph:
            out.append('<p>%s</p>' % _inline(' '.join(paragraph)))
            paragraph.clear()

    def flush_list():
        if list_kind:
            tag = 'ul' if list_kind == 'ul' else 'ol'
            items = ''.join('<li>%s</li>' % _inline(item) for item in list_items)
            out.append('<%s>%s</%s>' % (tag, items, tag))
            list_items.clear()

    def flush_quote():
        if quote:
            out.append('<blockquote><p>%s</p></blockquote>' % _inline(' '.join(quote)))
            quote.clear()

    def flush_all():
        flush_paragraph()
        flush_list()
        flush_quote()

    for line in lines:
        if fence is not None:
            if _FENCE.match(line):
                language, body = fence
                attr = ' class="language-%s"' % _escape(language) if language else ''
                out.append('<pre><code%s>%s</code></pre>' % (attr, _escape('\n'.join(body))))
                fence = None
            else:
                fence[1].append(line)
            continue
        fence_match = _FENCE.match(line)
        if fence_match:
            flush_all()
            fence = (fence_match.group(1), [])
            continue
        heading = _HEADING.match(line)
        if heading:
            flush_all()
            level = len(heading.group(1))
            headings += 1
            out.append('<h%d>%s</h%d>' % (level, _inline(heading.group(2)), level))
            continue
        if _HR.match(line):
            flush_all()
            out.append('<hr>')
            continue
        quote_match = _QUOTE.match(line)
        if quote_match:
            flush_paragraph()
            flush_list()
            quote.append(quote_match.group(1))
            continue
        item_match = _UL.match(line) or _OL.match(line)
        if item_match:
            kind = 'ul' if _UL.match(line) else 'ol'
            flush_paragraph()
            flush_quote()
            if list_kind != kind:
                flush_list()
                list_kind = kind
            list_items.append(item_match.group(1))
            continue
        if not line.strip():
            flush_all()
            list_kind = None
            continue
        flush_list()
        list_kind = None
        flush_quote()
        paragraph.append(line.strip())
    if fence is not None:
        language, body = fence
        attr = ' class="language-%s"' % _escape(language) if language else ''
        out.append('<pre><code%s>%s</code></pre>' % (attr, _escape('\n'.join(body))))
    flush_all()
    return out, headings


_STYLE = ('body{font-family:Georgia,serif;max-width:44em;margin:2em auto;'
          'padding:0 1em;line-height:1.55;color:#222}'
          'code{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.92em}'
          'pre{background:#f4f4f4;padding:.8em;overflow-x:auto}'
          'blockquote{border-left:3px solid #999;margin-left:0;padding-left:1em;color:#444}'
          'hr{border:none;border-top:1px solid #bbb}')


def build_html(text, title='Document'):
    """Render Markdown text (bounded subset) to a standalone HTML string."""
    blocks, _headings = _render(text)
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n%s\n</body>\n</html>\n'
            % (_escape(str(title or 'Document')), _STYLE, '\n'.join(blocks)))


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_html(path, text, title='Document'):
    """Write HTML to path (mode 0600) and return its record."""
    _blocks, headings = _render(text)
    data = build_html(text, title).encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), headings=headings)
