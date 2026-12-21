"""Read a book aloud from the offline library, with pause, resume, stop and bookmark.

The assistant calls handle() with each chat message. If the message is a reading request ("read Huckleberry Finn
to me", "pause", "resume", "stop", "bookmark"), it is handled here and the reply is returned. Any other message
returns None and goes to normal chat, so ordinary questions are never taken over.

Reading runs on a background thread, one per chat. The position is saved in the assistant database after every
passage, so "resume" carries on after a stop, a pause, or a restart of the service.

The speaker is passed in. The default uses the device speaker (devices.speak). A different speaker can be given
for tests or for a voice that is connected later.
"""
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime

import library_reader

CHUNK_CHARS = 600
STOPWORDS = {'a', 'an', 'the', 'of', 'and', 'in', 'on', 'to', 'by', 'for', 'my', 'me', 'book', 'please', 'aloud',
             'it', 'this', 'that', 'some', 'you', 'can', 'could', 'would', 'read', 'reading'}

SCHEMA = '''CREATE TABLE IF NOT EXISTS reading (
    session TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    bookmark INTEGER,
    status TEXT NOT NULL,
    updated TEXT NOT NULL
)'''

STOP = re.compile(r'^(?:please\s+)?(?:stop|quit|cancel|end|finish)(?:\s+(?:reading|the reading|it))?(?:\s+please)?[.!]?$', re.I)
PAUSE = re.compile(r'^(?:please\s+)?pause(?:\s+(?:reading|it))?(?:\s+please)?[.!]?$', re.I)
RESUME = re.compile(r'^(?:please\s+)?(?:resume|continue|carry on|keep reading|go on)(?:\s+(?:reading|it|the book|where (?:we|i) (?:left|stopped) off))?(?:\s+please)?[.!]?$', re.I)
BOOKMARK = re.compile(r'^(?:please\s+)?(?:bookmark(?: this| here| my place)?|mark (?:this|my|the) (?:place|page|spot)|save (?:my |this |the )?(?:place|spot|page))(?:\s+please)?[.!]?$', re.I)
READ = re.compile(r'^(?:please\s+)?(?:(?:can|could) you\s+)?(?:read|start reading|begin reading|read aloud|open)\s+(?P<rest>.+?)[.!?]?$', re.I)
TO_ME = re.compile(r'\s+(?:to me|aloud|out loud|for me)(?:\s+please)?$', re.I)
LEAD_ME = re.compile(r'^(?:me|us)\s+', re.I)
TRAIL_PLEASE = re.compile(r'\s+please$', re.I)

_threads = {}
_lock = threading.Lock()


def _words(text):
    return [w for w in re.findall(r'[a-z0-9]+', text.replace("'", '').lower()) if w not in STOPWORDS]


def find_book(folder, query):
    """The library book that best matches the words of the query, or None.

    Every meaningful word of the query must be in the title, or every meaningful word of the title must be in
    the query. The closest title wins, then the shorter one.
    """
    wanted = set(_words(query))
    if not wanted:
        return None
    best = None
    for entry in library_reader.sources(folder):
        title = set(_words(entry['title']))
        if not title:
            continue
        if wanted <= title or title <= wanted:
            score = (len(wanted & title) / len(wanted | title), -len(title))
            if best is None or score > best[0]:
                best = (score, entry)
    return best[1] if best else None


def parse(text):
    """('read', title) | ('stop',) | ('pause',) | ('resume',) | ('bookmark',) | None"""
    text = text.strip()
    if not text:
        return None
    for pattern, action in ((STOP, 'stop'), (PAUSE, 'pause'), (RESUME, 'resume'), (BOOKMARK, 'bookmark')):
        if pattern.match(text):
            return (action,)
    found = READ.match(text)
    if found:
        title = TRAIL_PLEASE.sub('', TO_ME.sub('', LEAD_ME.sub('', found.group('rest').strip()))).strip()
        return ('read', title) if title else None
    return None


def _now():
    return datetime.now().isoformat(timespec='seconds')


def _connect(db_path):
    db = sqlite3.connect(db_path)
    db.execute(SCHEMA)
    return db


def get_state(db_path, session):
    with closing(_connect(db_path)) as db:
        row = db.execute('SELECT source,position,bookmark,status FROM reading WHERE session=?', (session,)).fetchone()
    if not row:
        return None
    return dict(source=row[0], position=row[1], bookmark=row[2], status=row[3])


def _save(db_path, session, source, position, status, bookmark=None):
    with closing(_connect(db_path)) as db, db:
        if bookmark is None:
            db.execute('''INSERT INTO reading(session,source,position,bookmark,status,updated) VALUES(?,?,?,NULL,?,?)
                          ON CONFLICT(session) DO UPDATE SET source=excluded.source, position=excluded.position,
                          status=excluded.status, updated=excluded.updated''',
                       (session, source, position, status, _now()))
        else:
            db.execute('UPDATE reading SET bookmark=?, updated=? WHERE session=?', (bookmark, _now(), session))


def _next_chunk(text, offset):
    """The next passage from offset, cut at a sentence end when there is one."""
    end = min(len(text), offset + CHUNK_CHARS)
    if end < len(text):
        cut = max(text.rfind('. ', offset, end), text.rfind('.\n', offset, end), text.rfind('\n\n', offset, end))
        if cut > offset + CHUNK_CHARS // 2:
            end = cut + 1
    return text[offset:end], end


def _percent(position, total):
    return int(round(100 * position / total)) if total else 0


class _Session:
    def __init__(self, db_path, session, folder, source, speaker):
        self.db_path = db_path
        self.session = session
        self.folder = folder
        self.source = source
        self.speaker = speaker
        self.stop_flag = threading.Event()
        self.resume_flag = threading.Event()
        self.resume_flag.set()
        self.lock = threading.Lock()  # the status is written under this lock, by the thread and by the controls
        self.position = 0
        self.error = None
        self.thread = None

    def set_paused(self, paused):
        with self.lock:
            if paused:
                self.resume_flag.clear()
            else:
                self.resume_flag.set()
            _save(self.db_path, self.session, self.source, self.position, 'paused' if paused else 'reading')

    def run(self, position):
        entry, path = library_reader._source_path(self.folder, self.source)
        text = path.read_text(encoding='utf8', errors='replace')
        total = len(text)
        self.position = min(position, total)
        while not self.stop_flag.is_set() and self.position < total:
            self.resume_flag.wait()
            if self.stop_flag.is_set():
                break
            chunk, end = _next_chunk(text, self.position)
            try:
                self.speaker(chunk)
            except Exception as error:  # the speaker is the device; report it, do not crash the chat
                self.error = str(error)[:200]
                break
            with self.lock:
                self.position = end
                status = 'reading' if self.resume_flag.is_set() else 'paused'
                _save(self.db_path, self.session, self.source, self.position, status)
        if self.error:
            status = 'error'
        elif self.stop_flag.is_set():
            status = 'stopped'
        elif self.position >= total:
            status = 'finished'
            self.position = 0
        else:
            status = 'stopped'
        _save(self.db_path, self.session, self.source, self.position, status)


def _alive(state):
    return state is not None and state.thread is not None and state.thread.is_alive()


_kokoro = None


def _device_speaker(text):
    """Kokoro when its model and engine are installed, otherwise the device's existing speaker."""
    global _kokoro
    if _kokoro is None:
        try:
            import kokoro_voice
            _kokoro = kokoro_voice.make_speaker() if kokoro_voice.available() else False
        except ImportError:
            _kokoro = False
    if _kokoro:
        _kokoro(text)
        return
    from devices import speak
    speak(text)


def handle(db_path, session, text, folder=library_reader.DEFAULT_LIBRARY, speaker=None):
    """Reply to a reading request, or return None when the message is not one."""
    action = parse(text)
    if action is None:
        return None
    session = str(session or 'default')
    speaker = speaker or _device_speaker
    kind = action[0]
    with _lock:
        current = _threads.get(session)

    if kind == 'read':
        book = find_book(folder, action[1])
        if book is None:
            return None  # not a library title: let normal chat answer it
        if _alive(current):
            current.stop_flag.set()
            current.resume_flag.set()
            current.thread.join(timeout=5)
        state = _Session(db_path, session, folder, book['id'], speaker)
        with _lock:
            _threads[session] = state
        state.thread = threading.Thread(target=state.run, args=(0,), daemon=True)
        _save(db_path, session, book['id'], 0, 'reading')
        state.thread.start()
        state.thread.join(0.5)  # a speaker that fails at once is reported straight away
        if state.error:
            return f'I could not start reading {book["title"]} aloud: {state.error}'
        return f'Reading {book["title"]} aloud from the beginning. You can say pause, stop, or bookmark at any time.'

    saved = get_state(db_path, session)
    title = _title(folder, saved['source']) if saved else None

    if kind == 'pause':
        if not _alive(current):
            return 'Nothing is being read right now.'
        if not current.resume_flag.is_set():
            return f'{title} is already paused. Say resume to carry on.'
        current.set_paused(True)
        return f'Paused {title} at {_percent(current.position, _total(folder, current.source))}%. Say resume to carry on.'

    if kind == 'stop':
        if not _alive(current):
            if saved and saved['status'] == 'error':
                return f'The reading of {title} stopped because the speaker failed. Your place is saved.'
            if saved and saved['status'] in ('reading', 'paused'):
                _save(db_path, session, saved['source'], saved['position'], 'stopped')
            return 'Nothing is being read right now.' if not saved else f'Stopped. Your place in {title} is saved.'
        current.stop_flag.set()
        current.resume_flag.set()
        current.thread.join(timeout=5)
        place = _percent(current.position, _total(folder, current.source))
        return f'Stopped {title} at {place}%. Your place is saved. Say resume to carry on.'

    if kind == 'resume':
        if _alive(current):
            if current.resume_flag.is_set():
                return f'{title} is already being read.'
            current.set_paused(False)
            return f'Resuming {title}.'
        if not saved or saved['status'] == 'finished' or saved['source'] is None:
            return 'There is nothing to resume. Say read followed by a book title to start one.'
        state = _Session(db_path, session, folder, saved['source'], speaker)
        with _lock:
            _threads[session] = state
        state.thread = threading.Thread(target=state.run, args=(saved['position'],), daemon=True)
        state.thread.start()
        place = _percent(saved['position'], _total(folder, saved['source']))
        return f'Resuming {title} from {place}%.'

    if kind == 'bookmark':
        position = current.position if _alive(current) else (saved['position'] if saved else 0)
        if not saved and not _alive(current):
            return 'Nothing is open to bookmark. Say read followed by a book title to start one.'
        source = current.source if _alive(current) else saved['source']
        _save(db_path, session, source, position, saved['status'] if saved else 'stopped', bookmark=position)
        return f'Saved your place in {_title(folder, source)} at {_percent(position, _total(folder, source))}%.'
    return None


def _title(folder, source_id):
    for entry in library_reader.sources(folder):
        if entry['id'] == source_id:
            return entry['title']
    return source_id


def _total(folder, source_id):
    _, path = library_reader._source_path(folder, source_id)
    return len(path.read_text(encoding='utf8', errors='replace'))


def wait(session, timeout=30):
    """Wait until the reading in this chat has finished. Used by tests and by the status page."""
    with _lock:
        state = _threads.get(str(session or 'default'))
    if state and state.thread:
        state.thread.join(timeout)
    return state is not None and not _alive(state)
