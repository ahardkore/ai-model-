"""Quote integrity and keep-out enforcement for knowledge bundles.

A knowledge bundle is only worth building if every quoted line can be found
word for word in its source. This module ports that check from
RinDig/icm-architect `scripts/quotes.py` (MIT) into Grove, with the same rules
and no shell or network access:

- a quote is ``"verbatim line" (key position)``; ``key`` names a file in
  ``sources/raw/`` (its stem, or an alias from ``_meta/sources.txt``);
- transcripts are timed (lines start with ``[12:30]``), documents are paged
  (lines read ``Page 1``), anything else is matched anywhere;
- a cut is written ``...``; each piece must appear in order, and a cut may not
  drop a negation;
- every bullet under an "In their words" heading must be a cited quote;
- every phrase in ``_meta/keep-out.txt`` fails anywhere outside
  ``sources/raw/`` and ``_meta/``, frontmatter included.

A script can prove a quote is in the source. It cannot prove a paraphrase is
fair, which is why the walk test still needs a person.
"""
import bisect
import os
import re
from pathlib import Path

TIME = r"\d+(?::\d+)+"
QUOTE = re.compile(r'"([^"\n]+?)"\s*\(([A-Za-z0-9_.-]+)(?:\s+([^)]*))?\)')
ANY_QUOTE = re.compile(r'"([^"\n]+)"')
POSITION = re.compile(rf"({TIME})(?:\s*[–-]\s*({TIME}))?")
PAGE_POSITION = re.compile(r"(?:\bpp?\.?|\bpages?)\s*(\d+)(?:\s*[–-]\s*(\d+))?", re.I)
PAGE_LINE = re.compile(r"^\s*\[?page\s+(\d+)\]?\s*$", re.I)
CITATION_LIKE = re.compile(rf"{TIME}|\bpp?\.?\s*\d+|\bpages?\b|§", re.I)
WORDS_HEADING = re.compile(r"#{1,6}\s*in\s+(their|his|her|the speaker'?s?)\s+words", re.I)
NEGATION = re.compile(
    r"\b(never|not|no|none|nothing|nobody|without|cannot|neither|nor|hardly|"
    r"cant|dont|doesnt|didnt|isnt|arent|wasnt|werent|wont|wouldnt|shouldnt|couldnt)\b")
SKIP_DIRS = frozenset({"raw", "_meta", "_tools", "_templates", ".git", "_archive", "node_modules"})
NOT_NOTES = frozenset({"index.md", "_index.md", "log.md", "agents.md", "claude.md",
                       "gemini.md", "context.md"})
MAX_SOURCE_BYTES = 4 * 1024 * 1024


def _norm(text):
    text = text.lower().replace("\u2019", "'").replace("'", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text)).strip()


def _secs(stamp):
    total = 0
    for part in stamp.split(":"):
        total = total * 60 + int(part)
    return total


def _straighten(text):
    return text.replace("\u201c", '"').replace("\u201d", '"')


def _find_word(haystack, piece, start):
    """First place ``piece`` occurs at word boundaries, or -1.

    ``_norm`` leaves single spaces between words, so a match must start and
    end on a space (or the edge). Without this, "oil was dry" would verify
    against "soil was dry".
    """
    at = haystack.find(piece, start)
    while at >= 0:
        end = at + len(piece)
        if (at == 0 or haystack[at - 1] == ' ') and (end == len(haystack) or haystack[end] == ' '):
            return at
        at = haystack.find(piece, at + 1)
    return -1


def _match_in_order(pieces, haystack):
    """Return (missing piece or None, gaps between consecutive pieces)."""
    pos, gaps = 0, []
    for index, piece in enumerate(pieces):
        found = _find_word(haystack, piece, pos)
        if found < 0:
            return piece, gaps
        if index:
            gaps.append(haystack[pos:found])
        pos = found + len(piece)
    return None, gaps


def _read(path):
    try:
        if os.path.getsize(path) > MAX_SOURCE_BYTES:
            return ''
        return Path(path).read_text(encoding='utf-8-sig', errors='replace')
    except OSError:
        return ''


def load_sources(root):
    """Map citation key -> (kind, data) for every file under ``sources/raw/``."""
    root = Path(root)
    raw = root / 'sources' / 'raw'
    problems = []
    files = {}
    if raw.is_dir():
        for path in sorted(raw.iterdir()):
            if path.is_file() and not path.is_symlink() and not path.name.startswith('.'):
                files[path.stem] = path
    aliases = root / '_meta' / 'sources.txt'
    if aliases.is_file():
        for line in _read(aliases).splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                key, name = (part.strip() for part in line.split('=', 1))
                if (raw / name).is_file():
                    files[key] = raw / name
                else:
                    problems.append(f'_meta/sources.txt: {key} -> {name} is not in sources/raw/')
    sources = {}
    for key, path in files.items():
        if path.stat().st_size > MAX_SOURCE_BYTES:
            # Said out loud: a quote from this file could never be checked.
            problems.append(f'sources/raw/{path.name} is over {MAX_SOURCE_BYTES // (1024 * 1024)} MB '
                            'and was not read, so quotes from it cannot be checked')
            continue
        text = _read(path)
        paragraphs = []
        for line in text.splitlines():
            match = re.match(rf"\s*(?:\*\*)?\[({TIME})\](?:\*\*)?\s*(.*)", line)
            if match:
                paragraphs.append((_secs(match.group(1)), _norm(match.group(2))))
        if paragraphs:
            sources[key] = ('timed', paragraphs)
            continue
        pages, current = {}, None
        for line in text.splitlines():
            match = PAGE_LINE.match(line)
            if match:
                current = int(match.group(1))
                pages[current] = []
            elif current is not None:
                pages[current].append(line)
        if pages:
            sources[key] = ('paged', {page: _norm(' '.join(lines)) for page, lines in pages.items()})
        else:
            sources[key] = ('plain', _norm(text))
    return sources, problems


def check_quote(text, key, position, sources):
    """Return (error, warning, cut gaps) for one quoted span."""
    pieces = [_norm(piece) for piece in re.split(r'\.\.\.|\u2026', text) if _norm(piece)]
    if len(pieces) > 1 and any(len(piece.split()) < 2 for piece in pieces):
        return 'a piece of a cut quote is too short to verify', None, []
    kind, data = sources[key]
    if kind == 'plain':
        missing, gaps = _match_in_order(pieces, data)
        return (f'not found in the source: {missing[:60]}' if missing else None), None, gaps
    if kind == 'paged':
        match = PAGE_POSITION.search(position or '')
        if not match:
            return 'the citation has no page', None, []
        first, last = int(match.group(1)), int(match.group(2) or match.group(1))
        absent = [page for page in range(first, last + 1) if page not in data]
        if absent:
            return f'page {absent[0]} is not in the source', None, []
        missing, gaps = _match_in_order(pieces, ' '.join(data[page] for page in range(first, last + 1)))
        return (f'not found on the cited page: {missing[:60]}' if missing else None), None, gaps
    match = POSITION.search(position or '')
    if not match:
        return 'the citation has no timestamp', None, []
    start, end = _secs(match.group(1)), _secs(match.group(2) or match.group(1))
    times = [stamp for stamp, _ in data]
    low = bisect.bisect_right(times, start) - 1
    high = bisect.bisect_right(times, end) - 1
    wide = ' '.join(paragraph for _, paragraph in data[max(0, low - 1): high + 2])
    missing, gaps = _match_in_order(pieces, wide)
    if missing:
        return f'not found near that position: {missing[:60]}', None, gaps
    tight = ' '.join(paragraph for _, paragraph in data[max(0, low): high + 1])
    if _match_in_order(pieces, tight)[0]:
        return None, 'found in a neighboring paragraph, not the cited one', gaps
    return None, None, gaps


def _body_of(text):
    if text.startswith('---'):
        end = text.find('\n---', 3)
        if end != -1:
            return text[end + 4:]
    return text


def keep_out_patterns(root):
    path = Path(root) / '_meta' / 'keep-out.txt'
    if not path.is_file():
        return []
    lines = (line.strip() for line in _read(path).splitlines())
    return [re.compile(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', re.I)
            for phrase in lines if phrase and not phrase.startswith('{') and not phrase.startswith('#')]


def _check_words_sections(rel, body, sources, problems):
    inside = False
    for line in _straighten(body).splitlines():
        if line.lstrip().startswith('#'):
            inside = bool(WORDS_HEADING.match(line.strip()))
            continue
        if inside and re.match(r'\s*[-*]\s', line):
            if not any(match.group(2) in sources for match in QUOTE.finditer(line)):
                problems.append(f"{rel}: a bullet under 'In their words' has no cited quote: {line.strip()[:60]}")


def check(root, *, limit=600):
    """Check every quote and keep-out phrase in one bundle workspace.

    Returns ``{'ok', 'problems', 'warnings', 'cuts', 'notes', 'quotes', 'root'}``
    and never raises on unreadable files; a missing bundle simply reports that
    it has no sources.
    """
    root = Path(root)
    if not root.is_dir():
        return {'ok': False, 'root': str(root), 'problems': ['Workspace folder does not exist.'],
                'warnings': [], 'cuts': [], 'notes': 0, 'quotes': 0}
    sources, problems = load_sources(root)
    keep_out = keep_out_patterns(root)
    warnings, cuts = [], []
    if not sources:
        warnings.append('No sources under sources/raw/ yet; nothing can be cited.')

    notes = quotes = 0
    for rel, full in _iter_notes(root):
        text = _read(full)
        if any(pattern.search(text) for pattern in keep_out):
            problems.append(f'{rel}: contains a phrase from _meta/keep-out.txt')
        if Path(rel).name.lower() in NOT_NOTES:
            continue
        notes += 1
        body = _body_of(text)
        _check_words_sections(rel, body, sources, problems)
        straight = _straighten(body)
        cited = set()
        for match in QUOTE.finditer(straight):
            quote, key, position = match.group(1), match.group(2), match.group(3)
            cited.add(match.start())
            if key not in sources:
                if CITATION_LIKE.search(position or ''):
                    problems.append(f"{rel}: unknown source key '{key}' for: {quote[:50]}")
                continue
            quotes += 1
            error, warning, gaps = check_quote(quote, key, position, sources)
            where = f'{rel} ({key} {position or ""})'.replace(' )', ')')
            if error:
                problems.append(f'{where}: {error}')
            if warning:
                warnings.append(f'{where}: {warning}')
            if '...' in quote or '\u2026' in quote:
                cuts.append({'where': where, 'quote': quote})
                dropped = [gap for gap in gaps if NEGATION.search(gap)]
                if dropped and not error:
                    problems.append(f'{where}: a cut drops a negation: ...{dropped[0][:60]}...')
        for match in ANY_QUOTE.finditer(straight):
            if match.start() not in cited and len(match.group(1).split()) >= 8:
                warnings.append(f'{rel}: quoted words with no citation: {match.group(1)[:60]}')
        if len(problems) >= limit:
            problems.append(f'... stopped after {limit} problems.')
            break
    return {'ok': not problems, 'root': str(root), 'problems': problems,
            'warnings': warnings[:limit], 'cuts': cuts[:50],
            'notes': notes, 'quotes': quotes}


def _iter_notes(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.'))
        for name in sorted(filenames):
            if not name.endswith('.md') or name.startswith('.'):
                continue
            full = os.path.join(dirpath, name)
            yield os.path.relpath(full, root).replace('\\', '/'), full
