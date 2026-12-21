"""Library page: list, read and load the source texts.

Two kinds of text:
  * public sources: the clean train text of each source in the public corpus manifest. Read by source id only,
    so a page can never name a file outside the corpus folder.
  * saved books: books uploaded in Learn & train, stored per chat session in the assistant database.

Loading a public source puts it into the chat session you are in now, through the same books.learn() path that
uploads use. It is then available to chat for answers and citations. Reading never changes anything.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

PAGE_CHARS = 20000
DEFAULT_LIBRARY = 'experiments/ai-model-patch/data/public-corpus'


def _manifest(folder):
    path = Path(folder) / 'manifest.json'
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf8'))


def _catalog(folder):
    """The offline book library written by fetch_books.py: whole books, one plain-text file each."""
    path = Path(folder) / 'books' / 'catalog.json'
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding='utf8'))


def sources(folder):
    """One entry per source. The train shard is the readable text; the val shard is the held-out part.

    The offline book library (books/catalog.json) is listed too, as one entry per book.
    """
    entries = {}
    books = {book['id'] for book in _catalog(folder)}
    for book in _catalog(folder):
        entries[book['id']] = dict(id=book['id'], title=book['title'], subject=book.get('subject', 'fiction'),
                                   license=book.get('license', ''), characters=book.get('characters', 0),
                                   shard=book['shard'], author=book.get('author', ''),
                                   basis=book.get('basis', ''))
    for source in _manifest(folder).get('sources', []):
        if source['id'] in books:
            continue
        entry = entries.setdefault(source['id'], dict(id=source['id'], title=source['title'], subject=source['subject'],
                                                      license=source['license'], characters=0, shard=None,
                                                      author='', basis=''))
        entry['characters'] = max(entry['characters'], source.get('characters', 0))
        if source.get('split') == 'train' and source.get('shard'):
            entry['shard'] = source['shard']
    return sorted((e for e in entries.values() if e['shard']), key=lambda e: (e['subject'], e['title']))


def _source_path(folder, source_id):
    for entry in sources(folder):
        if entry['id'] == source_id:
            path = (Path(folder) / entry['shard']).resolve()
            root = Path(folder).resolve()
            if root not in path.parents or not path.is_file():
                raise ValueError('That text is not available on this device')
            return entry, path
    raise ValueError('Unknown source')


def read_source(folder, source_id, offset=0):
    entry, path = _source_path(folder, source_id)
    text = path.read_text(encoding='utf8', errors='replace')
    total = len(text)
    offset = max(0, min(int(offset), total))
    chunk = text[offset:offset + PAGE_CHARS]
    end = offset + len(chunk)
    return dict(id=entry['id'], title=entry['title'], text=chunk, offset=offset, total=total,
                next=end if end < total else None)


def load_source(folder, source_id, db_path, session, learn):
    """Put a public source into this chat session. `learn` is books.learn; it refuses duplicates."""
    entry, path = _source_path(folder, source_id)
    # The loader picks the parser from the name's extension, so the name always ends in .txt.
    label = entry['title'].replace('/', '-').replace('\\', '-') + '.txt'
    return learn(db_path, session, path, label)


def saved_books(db_path, session):
    with closing(sqlite3.connect(db_path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='books'").fetchone():
            return []
        rows = db.execute('SELECT id,name,parts,chars FROM books WHERE session=? ORDER BY id DESC', (session,))
        return [dict(id=i, name=n, parts=p, chars=c) for i, n, p, c in rows]


def read_book(db_path, session, book, after=0):
    """Passages of one saved book, in order, up to about PAGE_CHARS characters per page."""
    with closing(sqlite3.connect(db_path)) as db:
        found = db.execute('SELECT name FROM books WHERE id=? AND session=?', (book, session)).fetchone()
        if not found:
            raise ValueError('That book is not in this chat')
        passages, size, last = [], 0, int(after)
        for seq, label, body in db.execute(
                'SELECT seq,label,body FROM book_text WHERE session=? AND book=? AND seq>? ORDER BY seq LIMIT 500',
                (session, book, int(after))):
            if passages and size + len(body) > PAGE_CHARS:
                break
            passages.append(dict(seq=seq, label=label, body=body))
            size += len(body)
            last = seq
        more = db.execute('SELECT 1 FROM book_text WHERE session=? AND book=? AND seq>? LIMIT 1',
                          (session, book, last)).fetchone() is not None
    return dict(id=book, name=found[0], passages=passages, next=last if more else None)


def handle(db_path, req, folder=DEFAULT_LIBRARY, learn=None):
    command = req.get('command')
    session = str(req.get('session') or '').strip()
    if command == 'list':
        return dict(sources=sources(folder), books=saved_books(db_path, session) if session else [])
    if command == 'read-source':
        return read_source(folder, str(req.get('source', '')), req.get('offset', 0))
    if command == 'read-book':
        return read_book(db_path, session, int(req.get('book', 0)), req.get('after', 0))
    if command == 'load-source':
        if not session:
            raise ValueError('Open a chat first, so the text has somewhere to go')
        return dict(message=load_source(folder, str(req.get('source', '')), db_path, session, learn))
    raise ValueError(f'unknown library command: {command}')
