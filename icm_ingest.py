"""Fill ICM workspaces with the databases Grove already has.

The ICM repos ship two halves: `lme/ingest.py` turns a conversation history
into a file tree, and `lme/tools_write.py` lets an agent keep building it.
Grove has neither conversations on disk nor an empty tree: it has three small
SQLite stores, written every day, that no ICM file ever sees.

    assistant.db   turns, facts, notes, preferences, work   (one chat session each)
    packs.db       packs and their facts (subject, relation, value, ref)
    knowledge.db   the FTS document index Grove reads from (docs: source, body)

This module copies rows out of them into ICM-shaped markdown, so the memory
stops being scaffolding and starts holding what the owner already told Grove.
Two rules keep it honest:

- **the row is the source**. Every import copies the row, cites where it came
  from (`source: assistant.db#notes/acme`), and compares file contents on the
  next run, so a changed row updates the card and an unchanged one is left
  alone.
- **the form decides the shape**. A record library gets `records/` cards, a
  knowledge bundle gets `sources/raw/` plus `concepts/` quoting it, session
  memory gets leaves beside the chat notes, and a pipeline gets `input/`.
  Forms with no natural shelf are refused rather than filled with noise.

Standard library only (`sqlite3` is opened read-only and never created).
Attribution: RinDig/cost-of-remembering `lme/ingest.py` (MIT); card shapes from
RinDig/icm-architect `assets/templates/*` (MIT).
"""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import icm_core
import icm_forms
import icm_memory

SOURCES = ('notes', 'preferences', 'facts', 'work', 'turns', 'packs', 'documents', 'readings', 'books')
SOURCE_LABELS = {
    'notes': 'Saved notes',
    'preferences': 'Preferences',
    'facts': 'Taught answers (/teach)',
    'work': 'Work items',
    'turns': 'Chat turns',
    'packs': 'Installed knowledge packs',
    'documents': 'Indexed documents',
    'readings': 'Studied passages (/study)',
    'books': 'Uploaded books',
}
CHAT_SOURCES = ('notes', 'preferences', 'facts', 'work', 'turns')
CHAT_BOOKS = ('readings', 'books')  # also in the session database, read differently
MAX_BOOK_FILES = 20
SOURCE_OF = {'docs': 'documents', 'book_text': 'books'}
MAX_PACKS = 60          # packs read per import; the catalog ships 50
PACK_FACTS = 12         # facts sampled per pack, so every pack is represented
MAX_ROWS = 120
MAX_IMPORT_CHARS = 60000
MAX_ENTRIES = 600


def paths_from(cfg, chat_db=None):
    """The database paths Grove knows about, in one dict.

    Mirrors `Assistant`: an index set to False is switched off, not replaced
    by a `knowledge.db` in whatever folder the process happens to run from.
    """
    cfg = cfg if isinstance(cfg, dict) else {}
    index = cfg.get('index', 'knowledge.db')
    studio = cfg.get('studio_index')
    return {'chat': str(chat_db) if chat_db else None,
            'packs': str(cfg.get('packs_db') or 'packs.db'),
            'documents': str(index) if index else None,
            'library': str(studio) if studio else None}


def _connect(path):
    """Open a database read-only; never create one, never migrate one."""
    if not path:
        return None
    try:
        resolved = Path(path).expanduser()
        if not resolved.is_file():
            return None
        return sqlite3.connect(f'file:{resolved.as_posix()}?mode=ro', uri=True, timeout=2)
    except (sqlite3.Error, OSError, ValueError):
        return None


def _tables(db):
    try:
        return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        return set()


def _fetch(db, table, sql, params=(), limit=MAX_ROWS):
    """Up to ``limit`` rows, and whether more existed, so a cut is never silent."""
    if table not in _tables(db):
        return [], False
    try:
        got = list(db.execute(sql, params).fetchmany(limit + 1))
    except (sqlite3.Error, ValueError):
        return [], False
    return got[:limit], len(got) > limit


def _rows(db, table, sql, params=(), limit=MAX_ROWS):
    return _fetch(db, table, sql, params, limit)[0]


def _count(db, table):
    if table not in _tables(db):
        return 0
    try:
        return int(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
    except (sqlite3.Error, TypeError):
        return 0


def available(paths):
    """Which sources can be read right now, with row counts."""
    found = {}
    db = _connect(paths.get('chat'))
    if db:
        for name in CHAT_SOURCES:
            found[name] = _count(db, name)
        found['readings'] = _count(db, 'readings')
        found['books'] = _count(db, 'books')
        db.close()
    db = _connect(paths.get('packs'))
    if db:
        found['packs'] = _count(db, 'facts')
        db.close()
    for key in ('documents', 'library'):
        db = _connect(paths.get(key))
        if db:
            found['documents'] = max(found.get('documents', 0), _count(db, 'docs'))
            db.close()
    return found


def _slug(text, limit=48):
    clean = re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')
    return clean[:limit] or 'imported'


def _clean(text, limit=400):
    return ' '.join(str(text or '').split())[:limit]


def _stamp(when=None):
    moment = datetime.fromtimestamp(when, timezone.utc) if when else datetime.now(timezone.utc)
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def _frontmatter(meta, body):
    head = '\n'.join(f'{key}: {value}' for key, value in meta.items())
    return f'---\n{head}\n---\n\n{body.rstrip()}\n'


def _read_rows(paths, session, sources, limit=MAX_ROWS):
    """Read the chosen rows once. Returns ``(rows, clipped)``: ``clipped`` names the
    sources that had more rows than the limit, so the report can say so."""
    """Read the chosen rows once, normalised to ``{'title', 'body', ...}``."""
    wanted, rows, clipped = set(sources), {}, set()
    def take(db, table, sql, params=(), cap=None):
        got, over = _fetch(db, table, sql, params, limit if cap is None else cap)
        if over:
            clipped.add(SOURCE_OF.get(table, table))
        return got
    db = _connect(paths.get('chat')) if wanted & set(CHAT_SOURCES + CHAT_BOOKS) else None
    if db:
        if 'notes' in wanted:
            rows['notes'] = [{'title': _clean(title, 120), 'body': str(body or '')}
                             for title, body in take(
                                 db, 'notes',
                                 'SELECT title, body FROM notes WHERE session=? ORDER BY title',
                                 (session,), limit)]
        if 'preferences' in wanted:
            rows['preferences'] = [{'title': _clean(title, 120), 'body': str(body or '')}
                                   for title, body in take(
                                       db, 'preferences',
                                       'SELECT title, body FROM preferences WHERE session=? ORDER BY title',
                                       (session,), limit)]
        if 'facts' in wanted:
            rows['facts'] = [{'title': _clean(question, 200), 'body': str(answer or '')}
                             for question, answer in take(
                                 db, 'facts',
                                 'SELECT question, answer FROM facts WHERE session=? ORDER BY question',
                                 (session,), limit)]
        if 'work' in wanted:
            rows['work'] = [{'id': int(row_id), 'title': _clean(body, 80), 'body': str(body or ''),
                             'due': _clean(due, 40) or 'unscheduled'}
                            for row_id, body, due in take(
                                db, 'work',
                                'SELECT id, body, due FROM work WHERE session=? AND done=0 ORDER BY due, id',
                                (session,), limit)]
        if 'turns' in wanted:
            rows['turns'] = [{'title': f'Turn {int(row_id)}',
                              'body': f'Q: {_clean(question, 200)}\nA: {str(answer or "")[:600]}',
                              'id': int(row_id)}
                             for row_id, question, answer in take(
                                 db, 'turns',
                                 'SELECT id, question, answer FROM turns WHERE session=? ORDER BY id DESC',
                                 (session,), limit)][::-1]
        if 'readings' in wanted:
            rows['readings'] = []
            for digest, source, body, cards in take(
                    db, 'readings',
                    'SELECT digest, source, body, cards FROM readings WHERE session=? ORDER BY rowid',
                    (session,), limit):
                try:
                    examples = len(json.loads(cards or '[]'))
                except ValueError:
                    examples = 0
                rows['readings'].append({'digest': str(digest), 'title': _clean(source, 120) or str(digest)[:10],
                                         'body': str(body or ''), 'cards': examples})
        if 'books' in wanted:
            rows['books'] = []
            for book_id, name, parts in take(
                    db, 'books', 'SELECT id, name, parts FROM books WHERE session=? ORDER BY id',
                    (session,), limit):
                texts = take(db, 'book_text',
                              'SELECT seq, label, body FROM book_text WHERE session=? AND book=? ORDER BY seq',
                              (session, book_id), limit)
                rows['books'].append({
                    'id': int(book_id), 'title': _clean(name, 120) or f'book {book_id}',
                    'total': int(parts or 0),
                    'parts': [{'seq': int(seq), 'label': _clean(label, 120), 'body': str(body or '')}
                              for seq, label, body in texts]})
        db.close()
    if 'packs' in wanted:
        db = _connect(paths.get('packs'))
        if db:
            packs = [{'name': str(name), 'title': _clean(title, 120), 'source': _clean(source, 160),
                      'license': _clean(license, 40), 'version': _clean(version, 20)}
                     for name, title, source, license, version in take(
                         db, 'packs',
                         'SELECT name, title, source, license, version FROM packs ORDER BY name', (),
                         MAX_PACKS)]
            # Every pack gets up to PACK_FACTS facts (by subject), so the import
            # covers the whole catalog instead of the first packs alphabetically.
            facts, over = _fetch(
                db, 'facts',
                'SELECT pack, subject, relation, value, ref FROM ('
                ' SELECT pack, subject, relation, value, ref, ROW_NUMBER() OVER ('
                ' PARTITION BY pack ORDER BY subject, relation) AS n FROM facts)'
                ' WHERE n <= ? ORDER BY pack, subject, relation',
                (PACK_FACTS,), MAX_PACKS * PACK_FACTS)
            if over or db.execute('SELECT 1 FROM facts GROUP BY pack HAVING COUNT(*) > ? LIMIT 1',
                                  (PACK_FACTS,)).fetchone():
                clipped.add('packs')
            by_pack = {}
            for pack, subject, relation, value, ref in facts:
                by_pack.setdefault(pack, []).append(
                    {'subject': str(subject), 'relation': str(relation),
                     'value': str(value), 'ref': str(ref or '')})
            rows['packs'] = [dict(pack, facts=by_pack[pack['name']]) for pack in packs
                             if pack['name'] in by_pack]
            db.close()
    if 'documents' in wanted:
        for key in ('documents', 'library'):
            db = _connect(paths.get(key))
            if not db:
                continue
            docs = [{'source': str(source), 'body': str(body or '')}
                    for source, body in take(db, 'docs', 'SELECT source, body FROM docs ORDER BY source',
                                              (), limit)]
            db.close()
            if docs:
                rows['documents'] = docs
                break
    return rows, sorted(clipped)


def _record_card(row, *, when):
    """A record card in the shape `_templates/record/` defines."""
    lines = ['## Where it stands', '',
             '- Status: active',
             '- Owner: the person this memory belongs to',
             f'- Since: {when[:10]}', '',
             '## What it holds', '']
    body = [line.strip() for line in str(row.get('body') or '').splitlines() if line.strip()]
    lines += [f'- {_clean(line, 400)}' for line in body] or ['- (the row was empty when it was imported)']
    lines += ['', '## History', '', '| Date | Change |', '|---|---|',
              f'| {when[:10]} | imported from the session database |']
    return '\n'.join(lines)


IMPORT_ROOM = MAX_IMPORT_CHARS - 1024


def digest(text):
    return hashlib.sha256(str(text).encode('utf-8', 'replace')).hexdigest()[:6]


CITE_END = re.compile(r'\[source: ([^\]]+)\]\s*$')


def _fit(rows):
    """Keep rows under the import limit, and say how many were left out."""
    kept, used = [], 0
    for row in rows:
        size = len(row.encode('utf-8')) + 1
        if used + size > IMPORT_ROOM:
            break
        kept.append(row)
        used += size
    left = len(rows) - len(kept)
    if left:
        kept.append(f'- ({left} more row(s) were left out to keep this file under 60 KiB)')
    return kept


def _words(text, limit):
    """Shorten text to at most ``limit`` characters, at a word boundary, marking the cut.

    A quote cut mid-word cannot be checked against its source, so the cut always
    falls between words and ends with ``...``, the form the quote checker accepts.
    """
    text = ' '.join(str(text or '').split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    head = head.rsplit(' ', 1)[0] if ' ' in head else head
    return head + ' ...'


def _cut(text, room=IMPORT_ROOM):
    """Cut text to a byte budget, marking the cut so nobody mistakes it for the whole."""
    data = str(text or '').encode('utf-8')
    if len(data) <= room:
        return str(text or '')
    return data[:room].decode('utf-8', 'ignore') + f'\n\n[cut at {room} bytes to fit the import limit]'


def _unique(path, used, ident):
    """A path no other entry in this import claims; stable because ``ident`` is the row."""
    if path not in used:
        used.add(path)
        return path
    stem, dot, ext = path.rpartition('.')
    candidate = f'{stem}-{digest(ident)}.{ext}'
    used.add(candidate)
    return candidate


def _row_key(source, row):
    if source in ('work', 'turns'):
        return str(row['id'])
    if source == 'readings':
        return str(row['digest'])
    return str(row['title'])


def _cite(origin, key):
    return f'[source: {origin}/{_clean(key, 160).replace("]", ")")}]'


def _group_source(source, data, origin):
    """One verbatim file per source group, for bundle and pipeline targets."""
    title = f'{SOURCE_LABELS[source]} ({Path(origin.split("#")[0]).name})'
    head = [f'# {title}', '',
            f'Copied from `{origin}` on import. Each row is copied with its whitespace folded, '
            'and long rows are cut: quote a row and check the quote against it.', '']
    rows = []
    for row in data:
        if source == 'work':
            rows.append(f'- {row["due"]}: {_clean(row["body"], 300)}')
        elif source == 'turns':
            rows.append(f'- Turn {row["id"]}: {_clean(row["body"], 400)}')
        else:
            rows.append(f'- {row["title"]}: {_clean(row["body"], 300)}')
    return title, '\n'.join(head + _fit(rows))


def _bundle_source(pack, when, key):
    head = [f'# {pack["title"]} ({key})', '',
            f'Pack `{pack["name"]}`, version {pack["version"]}, {pack["license"]}, from {pack["source"]}.',
            f'Exported {when}. Quote a value as `("value" ({key}))`.', '', '## Facts', '']
    rows = []
    for fact in pack['facts']:
        rows.append(f'- {fact["subject"]} — {fact["relation"]}: {fact["value"]}'
                    + (f' (ref: {fact["ref"]})' if fact['ref'] else ''))
    return '\n'.join(head + _fit(rows))


def _concept_card(subject, facts, pack, when):
    key = pack['key']
    quotes, rows = [], []
    for fact in facts[:12]:
        value = _words(fact['value'], 300)
        if value and '"' not in value:
            quotes.append(f'- "{value}" ({key})')
        rows.append(f'- {fact["relation"]}: {value}'
                    + (f' (ref: {fact["ref"]})' if fact['ref'] else ''))
    body = [f'# {subject}', '',
            f'Imported from pack `{pack["name"]}` on {when[:10]}. The quotes are copied from '
            f'`sources/raw/{key}.md`; nothing here is paraphrased.', '']
    if quotes:
        body += ['## In their words', '', *quotes, '']
    body += ['## What the pack says', '', *rows, '',
             '## Related', '', f'- [source](../sources/raw/{key}.md), {pack["title"]}']
    return '\n'.join(body)


def _doc_card(doc, key, when):
    return '\n'.join([
        f'# {Path(doc["source"]).stem}', '',
        f'**File:** `{doc["source"]}`. Copy in `sources/raw/{key}.md` (written by the same import).',
        f'**How to cite:** `({key})`.', '',
        f'Imported {when[:10]} from the document index; the raw copy is verbatim, so quotes can be checked.',
        '', '## Parts', '', '| Position | What it covers | Concept |', '|---|---|---|',
        '| (whole document) | imported as one source | (none yet) |', '',
        '## Gaps', '', '- The index stores text only; page and timestamp positions are not in it.'])


def _pack_blocks(blocks):
    """Group book sections into files that each fit the import limit."""
    files, current, used = [], [], 0
    for block in blocks:
        size = len(block.encode('utf-8')) + 2
        if current and used + size > IMPORT_ROOM:
            files.append('\n\n'.join(current))
            current, used = [], 0
        current.append(block)
        used += size
    if current:
        files.append('\n\n'.join(current))
    if len(files) > MAX_BOOK_FILES:
        files = files[:MAX_BOOK_FILES]
        files[-1] += '\n\n[the rest of the book was not copied: it is longer than the import allows]'
    return files


def _memory_lines(source, rows, origin):
    """Bullets for session memory: one row each, cited by a key that never changes."""
    lines, seen = [], {}

    def key_for(name):
        seen[name] = seen.get(name, 0) + 1
        return name if seen[name] == 1 else f'{name}#{seen[name]}'

    if source == 'readings':
        for item in rows:
            lines.append(f'- Studied [{item["title"]}]: {_clean(item["body"], 200)} '
                         f'({item["cards"]} training examples) {_cite(origin, item["digest"])}')
        return lines
    if source == 'books':
        for book in rows:
            for part in book['parts'][:8]:
                label = part['label'] or f'part {part["seq"]}'
                lines.append(f'- Book {book["title"]}, {label}: {_clean(part["body"], 200)} '
                             f'{_cite(origin, str(book["id"]) + "/" + str(part["seq"]))}')
        return lines
    if source == 'packs':
        for pack in rows:
            for fact in pack['facts'][:8]:
                key = key_for(f'{pack["name"]}/{fact["subject"]}/{fact["relation"]}')
                lines.append(f'- Pack `{pack["name"]}`: {fact["subject"]} — {fact["relation"]}: '
                             f'{_clean(fact["value"], 160)} {_cite(origin, key)}')
        return lines
    if source == 'documents':
        for doc in rows:
            lines.append(f'- Doc {Path(doc["source"]).name}: {_clean(doc["body"], 200)} '
                         f'{_cite(origin, doc["source"])}')
        return lines
    for row in rows:
        key = key_for(_row_key(source, row))
        if source == 'work':
            lines.append(f'- Open work ({row["due"]}): {_clean(row["body"], 240)} {_cite(origin, key)}')
        elif source == 'turns':
            lines.append(f'- Turn {row["id"]}: {_clean(row["body"], 260)} {_cite(origin, key)}')
        elif source == 'facts':
            lines.append(f'- Taught: {row["title"]} -> {_clean(row["body"], 240)} {_cite(origin, key)}')
        else:
            lines.append(f'- {source.capitalize()[:-1]}: {row["title"]} — {_clean(row["body"], 240)} '
                         f'{_cite(origin, key)}')
    return lines


MEMORY_LEAVES = {'notes': 'topics/notes.md', 'preferences': 'topics/preferences.md',
                 'facts': 'topics/facts.md', 'work': 'topics/work.md',
                 'turns': 'events/timeline.md', 'packs': 'topics/packs.md',
                 'documents': 'topics/documents.md', 'readings': 'topics/readings.md',
                 'books': 'topics/books.md'}


def _form_of(workspace):
    """A session memory folder is not a workspace; do not guess a form for it."""
    workspace = Path(workspace)
    if (workspace / '_meta.json').is_file() or workspace.parent.name == 'sessions':
        return 'memory'
    return icm_forms.detect_form(workspace) if workspace.is_dir() else 'library'


def _target(workspace, form):
    if workspace is None or form == 'memory':
        return {'kind': 'memory', 'root': Path(workspace), 'form': 'memory'}
    folder = {'library': 'records', 'pipeline': 'input'}.get(form)
    if form == 'bundle':
        return {'kind': 'bundle', 'root': Path(workspace), 'form': form}
    if folder:
        return {'kind': form, 'root': Path(workspace), 'form': form, 'folder': folder}
    return {'kind': 'unsupported', 'root': Path(workspace), 'form': form}


def plan(paths, session='', *, sources=SOURCES, limit=MAX_ROWS, workspace=None, form=None, when=None):
    """Work out what an import would write, without touching disk."""
    # An explicit empty list means "nothing", never "everything".
    chosen = list(SOURCES) if sources is None else [name for name in sources if name in SOURCES]
    when = _stamp(when)
    if workspace is None:
        raise ValueError('Name the folder to import into: session memory or a workspace.')
    if form is None:
        form = _form_of(Path(workspace))
    target = _target(workspace, form)
    if target['kind'] == 'unsupported':
        raise ValueError(f'A {form} workspace has no shelf for imported rows: use a library '
                         '(records/), a bundle (sources/ + concepts/), a pipeline (input/) or session memory.')
    rows, clipped = _read_rows(paths, session, chosen, limit=limit)
    # Cite the database's file name, never its directory: workspace files can be
    # shared, and the gate recognises provenance by the `.db#` shape alone.
    def name_of(key):
        return Path(paths[key]).name if paths.get(key) else None
    origins = {'notes': name_of('chat'), 'preferences': name_of('chat'), 'facts': name_of('chat'),
               'work': name_of('chat'), 'turns': name_of('chat'), 'packs': name_of('packs'),
               'documents': name_of('documents') or name_of('library'),
               'readings': name_of('chat'), 'books': name_of('chat')}
    used, entries = set(), []
    for source in chosen:
        data = rows.get(source) or []
        if not data:
            continue
        origin = f'{Path(origins.get(source) or source).name}#{source}'
        if target['kind'] == 'memory':
            entries.append({'source': source, 'path': MEMORY_LEAVES[source], 'mode': 'lines',
                            'lines': _memory_lines(source, data, origin)})
            continue
        if source in CHAT_SOURCES:
            title, body = _group_source(source, data, origin)
            name = _slug(f'{source}-{Path(origins.get(source) or source).stem}')
            if target['kind'] == 'library':
                for row in data:
                    ident = f'{origins.get(source)}#{source}/{_row_key(source, row)}'
                    path = _unique(f'records/{_slug(row["title"])}.md', used, ident)
                    meta = {'type': 'record', 'status': 'active', 'description': row['title'],
                            'source': ident, 'imported': when}
                    entries.append({'source': source, 'path': path, 'mode': 'file',
                                    'content': _frontmatter(meta, _record_card(row, when=when))})
            else:
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                meta = {'type': 'source', 'description': _clean(title, 120), 'status': 'verbatim',
                        'source': f'{origins.get(source)}#{source}', 'imported': when}
                path = _unique(f'{folder}/{name}.md', used, f'{origins.get(source)}#{source}')
                entries.append({'source': source, 'path': path, 'mode': 'file',
                                'content': _frontmatter(meta, body)})
            continue
        if source == 'readings':
            for item in data:
                ident = f'{origins["readings"]}#readings/{item["digest"]}'
                if target['kind'] == 'library':
                    meta = {'type': 'record', 'status': 'active', 'description': item['title'],
                            'source': ident, 'imported': when}
                    path = _unique(f'records/{_slug(item["title"])}.md', used, ident)
                    entries.append({'source': source, 'path': path, 'mode': 'file',
                                    'content': _frontmatter(meta, _record_card(
                                        {'body': _cut(item['body'], 2000)}, when=when))})
                    continue
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                path = _unique(f'{folder}/reading-{_slug(item["title"])}.md', used, ident)
                meta = {'type': 'source', 'description': _clean(item['title'], 120), 'status': 'verbatim',
                        'source': ident, 'imported': when}
                entries.append({'source': source, 'path': path, 'mode': 'file',
                                'content': _frontmatter(meta, f'# Studied: {item["title"]}\n\n'
                                                              + _cut(item['body']))})
            continue
        if source == 'books':
            for book in data:
                ident = f'{origins["books"]}#books/{book["id"]}'
                if target['kind'] == 'library':
                    labels = [part['label'] or f'part {part["seq"]}' for part in book['parts']]
                    meta = {'type': 'record', 'status': 'active', 'description': book['title'],
                            'source': ident, 'imported': when}
                    path = _unique(f'records/{_slug(book["title"])}.md', used, ident)
                    entries.append({'source': source, 'path': path, 'mode': 'file',
                                    'content': _frontmatter(meta, _record_card(
                                        {'body': '\n'.join(labels) or '(no text was indexed)'}, when=when))})
                    continue
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                blocks = [f'## {part["label"] or "Part " + str(part["seq"])}\n\n' + _cut(part['body'])
                          for part in book['parts']]
                files = _pack_blocks(blocks) or ['(no text was indexed for this book)']
                for number, text in enumerate(files, 1):
                    stem = _slug(book['title'], 40) + ('' if number == 1 else f'-{number}')
                    path = _unique(f'{folder}/book-{stem}.md', used, f'{ident}/{number}')
                    label = f'{book["title"]} (part {number} of {len(files)})'
                    meta = {'type': 'source', 'description': _clean(label, 120), 'status': 'verbatim',
                            'source': ident, 'imported': when}
                    entries.append({'source': source, 'path': path, 'mode': 'file',
                                    'content': _frontmatter(meta, f'# {label}\n\n{text}')})
            continue
        if source == 'packs':
            for pack in data:
                folder = 'sources/raw' if target['kind'] in ('bundle', 'pipeline') else target['folder']
                ident = f'{origins["packs"]}#pack/{pack["name"]}'
                path = _unique(f'{folder}/{_slug(pack["name"], 40)}.md', used, ident)
                # The raw file's stem is the citation key, so quotes and files always agree.
                pack['key'] = Path(path).stem
                meta = {'type': 'source', 'description': _clean(pack['title'], 120), 'status': 'verbatim',
                        'source': ident, 'imported': when}
                entries.append({'source': 'packs', 'path': path, 'mode': 'file',
                                'content': _frontmatter(meta, _bundle_source(pack, when, pack['key']))})
                if target['kind'] != 'bundle':
                    continue
                by_subject = {}
                for fact in pack['facts']:
                    by_subject.setdefault(_slug(fact['subject']), []).append(fact)
                for slug, facts in list(by_subject.items())[:60]:
                    cpath = _unique(f'concepts/{slug}.md', used, f'{ident}/{slug}')
                    # A copy of pack rows, not a checked claim: `active`, so the gate does not
                    # demand a quote for every line of prose the import wrote around them.
                    meta = {'type': 'concept', 'description': _clean(facts[0]['subject'], 120),
                            'status': 'active', 'source': ident, 'imported': when}
                    entries.append({'source': 'packs', 'path': cpath, 'mode': 'file',
                                    'content': _frontmatter(meta, _concept_card(facts[0]['subject'], facts,
                                                                                pack, when))})
            continue
        if source == 'documents':
            for doc in data:
                ident = f'{origins["documents"]}#docs/{doc["source"]}'
                folder = 'sources/raw' if target['kind'] == 'bundle' else target['folder']
                path = _unique(f'{folder}/{_slug(Path(doc["source"]).stem, 48)}.md', used, ident)
                key = Path(path).stem
                raw = _cut(doc['body']) or '(the index held no text for this document)'
                meta = {'type': 'source', 'description': _clean(Path(doc['source']).name, 120),
                        'status': 'verbatim', 'source': ident, 'imported': when}
                entries.append({'source': 'documents', 'path': path, 'mode': 'file',
                                'content': _frontmatter(meta, f'# {Path(doc["source"]).stem}\n\n{raw}')})
                if target['kind'] != 'bundle':
                    continue
                meta = {'type': 'source', 'description': _clean(Path(doc['source']).name, 120),
                        'status': 'verbatim', 'source': ident, 'imported': when}
                cpath = _unique(f'sources/{key}.md', used, f'{ident}/card')
                entries.append({'source': 'documents', 'path': cpath, 'mode': 'file',
                                'content': _frontmatter(meta, _doc_card(doc, key, when))})
    return {'form': target['form'], 'target': str(target['root']), 'when': when,
            'entries': entries[:MAX_ENTRIES], 'sources': chosen,
            'clipped': clipped, 'dropped': max(0, len(entries) - MAX_ENTRIES),
            'counts': {source: len(rows.get(source) or []) for source in chosen}}


def _same_data(before, content, when):
    """True when a re-import would write the same file, ignoring the import date.

    The file keeps the date it was first imported. Render the new content with that
    date in place of this run's date, then compare it with the file. Only a real
    change in the data can make the two differ.
    """
    match = re.search(r'^imported: (\S+)$', before, re.M)
    if not match:
        return before == content
    kept = match.group(1)
    return before == content.replace(when, kept).replace(when[:10], kept[:10])


def _existing(path):
    try:
        return Path(path).read_bytes().decode('utf-8', errors='replace')
    except OSError:
        return ''


def _merge(before, lines):
    """Bring a memory leaf up to date: replace changed rows, add new ones.

    A row is identified by the citation at the end of its bullet, so an edited
    row replaces its old line instead of sitting beside it. Owner prose and
    lines without a citation are left alone. Returns (text, changed, added).
    """
    rows = before.splitlines()
    where = {}
    for position, row in enumerate(rows):
        found = CITE_END.search(row)
        if found and row.startswith('- '):
            where[found.group(1)] = position
    changed = added = 0
    for line in lines:
        found = CITE_END.search(line)
        key = found.group(1) if found else None
        if key is not None and key in where:
            if rows[where[key]] != line:
                rows[where[key]] = line
                changed += 1
            continue
        if key is None and line in rows:
            continue
        rows.append(line)
        if key is not None:
            where[key] = len(rows) - 1
        added += 1
    return '\n'.join(rows).rstrip('\n') + '\n', changed, added


def apply(paths, session='', *, sources=SOURCES, limit=MAX_ROWS, workspace=None, form=None,
          when=None, dry_run=False):
    """Write the planned import. Idempotent: unchanged rows are left alone."""
    result = plan(paths, session, sources=sources, limit=limit, workspace=workspace, form=form, when=when)
    root = Path(result['target'])
    report = {'form': result['form'], 'root': str(root), 'dry_run': bool(dry_run),
              'written': [], 'updated': [], 'unchanged': 0, 'skipped': [],
              'sources': result['counts'], 'when': result['when'],
              'clipped': result['clipped'], 'dropped': result['dropped']}
    if result['form'] != 'memory' and not root.is_dir():
        raise ValueError('That workspace folder does not exist.')
    if dry_run:
        report['plan'] = [{'source': entry['source'], 'path': entry['path']} for entry in result['entries']]
        report['planned'] = len(result['entries'])
        return report
    if result['form'] == 'memory':
        # The session memory owns its own catalogs; init() is idempotent.
        icm_memory.init(root.parent.parent, session or root.name)
    workspace_api = icm_core.Workspace(root)
    for entry in result['entries']:
        path = root / entry['path']
        before = _existing(path)
        if entry['mode'] == 'lines':
            if not entry['lines']:
                continue
            if before:
                text, changed, added = _merge(before, entry['lines'])
                if not changed and not added:
                    report['unchanged'] += 1
                    continue
            else:
                title = Path(entry['path']).stem.replace('-', ' ').capitalize()
                header = (f'---\ntype: note\ntitle: {title}\ndate: {result["when"][:10]}\n'
                          f'status: active\nimported: {result["when"]}\n---\n\n'
                          f'# {title}\n\nImported from this workspace\'s databases. Every line names its row.\n\n')
                text = header + '\n'.join(entry['lines']) + '\n'
            if len(text.encode('utf-8')) > MAX_IMPORT_CHARS:
                report['skipped'].append({'path': entry['path'], 'reason': 'more than 60 KiB of rows'})
                continue
            written = workspace_api.write_file(entry['path'], text)
            if written.startswith(('Error:', 'No such')):
                report['skipped'].append({'path': entry['path'], 'reason': written})
            else:
                (report['updated'] if before else report['written']).append(entry['path'])
            continue
        content = entry['content']
        if len(content.encode('utf-8')) > MAX_IMPORT_CHARS:
            report['skipped'].append({'path': entry['path'], 'reason': 'more than 60 KiB of rows'})
            continue
        if before and _same_data(before, content, result['when']):
            report['unchanged'] += 1
            continue
        written = workspace_api.write_file(entry['path'], content)
        if written.startswith(('Error:', 'No such')):
            report['skipped'].append({'path': entry['path'], 'reason': written})
            continue
        (report['updated'] if before else report['written']).append(entry['path'])
    try:
        icm_core.index(root, recursive=True)
    except (OSError, ValueError):
        pass
    report['totals'] = {'written': len(report['written']), 'updated': len(report['updated']),
                        'unchanged': report['unchanged'], 'skipped': len(report['skipped'])}
    return report


def summary(report):
    """One-paragraph, chat-sized rendering of an import report."""
    totals = report.get('totals') or {'written': len(report.get('written', [])),
                                      'updated': len(report.get('updated', [])),
                                      'unchanged': report.get('unchanged', 0),
                                      'skipped': len(report.get('skipped', []))}
    # A cut is said out loud: the import never silently keeps a prefix.
    cuts = []
    if report.get('clipped'):
        cuts.append('Cut at the import limit for ' + ', '.join(report['clipped'])
                    + '; the rest was left out.')
    if report.get('dropped'):
        cuts.append(f'{report["dropped"]} more file(s) were over the {MAX_ENTRIES}-file cap and left out.')
    if report.get('dry_run'):
        return (f'Plan: {report.get("planned", 0)} file(s) into `{report["root"]}` '
                f'({report["form"]}). Nothing written yet.' + ''.join(' ' + cut for cut in cuts))
    parts = [f'Imported into `{report["root"]}` ({report["form"]}): {totals["written"]} new, '
             f'{totals["updated"]} updated, {totals["unchanged"]} unchanged']
    if totals['skipped']:
        parts.append(f'{totals["skipped"]} skipped')
    line = ', '.join(parts) + '.'
    rows = {name: count for name, count in (report.get('sources') or {}).items() if count}
    if rows:
        line += ' Rows read: ' + ', '.join(f'{name} {count}' for name, count in rows.items()) + '.'
    if report.get('written'):
        line += ' New: ' + ', '.join(f'`{path}`' for path in report['written'][:6]) + '.'
    if report.get('skipped'):
        line += ' First skip: ' + report['skipped'][0]['reason']
    return line + ''.join(' ' + cut for cut in cuts)
