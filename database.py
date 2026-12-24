"""Shared session-database policy and versioned, transactional migrations.

WAL permits readers during imports; writes still serialize. Busy waits are
bounded to two seconds and surfaced as retryable application errors.
"""
import errno
import sqlite3
import os

VERSION = 2


class DatabaseBusy(ValueError):
    pass


def _busy(error):
    if (getattr(error, 'sqlite_errorcode', 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise DatabaseBusy('Workspace database is busy; retry shortly') from error
    raise error


class Connection(sqlite3.Connection):
    def execute(self, *args, **kwargs):
        try:
            return super().execute(*args, **kwargs)
        except sqlite3.OperationalError as error:
            _busy(error)

    def executemany(self, *args, **kwargs):
        try:
            return super().executemany(*args, **kwargs)
        except sqlite3.OperationalError as error:
            _busy(error)

    def commit(self):
        try:
            return super().commit()
        except sqlite3.OperationalError as error:
            _busy(error)

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        except sqlite3.OperationalError as error:
            _busy(error)


SCHEMA = [
    'CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT)',
    'CREATE INDEX IF NOT EXISTS turns_project ON turns(session,id)',
    'CREATE TABLE IF NOT EXISTS facts(session TEXT,question TEXT,answer TEXT,PRIMARY KEY(session,question))',
    'CREATE TABLE IF NOT EXISTS notes(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title))',
    'CREATE TABLE IF NOT EXISTS preferences(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title))',
    'CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY,session TEXT,body TEXT,due TEXT,done INTEGER DEFAULT 0)',
    'CREATE INDEX IF NOT EXISTS work_session_due ON work(session,done,due)',
    'CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY,session TEXT,stamp TEXT,command TEXT)',
    'CREATE INDEX IF NOT EXISTS activity_session ON activity(session,id)',
    'CREATE TABLE IF NOT EXISTS session_generations(session TEXT PRIMARY KEY,generation INTEGER NOT NULL)',
]

CHAT_ROUTES = (
    'CREATE TABLE IF NOT EXISTS chat_routes(turn_id INTEGER PRIMARY KEY REFERENCES turns(id) ON DELETE CASCADE, session TEXT NOT NULL, data TEXT NOT NULL)',
    'CREATE INDEX IF NOT EXISTS chat_routes_session ON chat_routes(session,turn_id)',
)


def migrate(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= VERSION:
        return
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('BEGIN IMMEDIATE')
    try:
        current = db.execute('PRAGMA user_version').fetchone()[0]
        if current < 1:
            for sql in SCHEMA:
                db.execute(sql)
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(question,answer,content='turns',content_rowid='id')")
            except sqlite3.OperationalError as error:
                if 'no such module' not in str(error):
                    raise
            else:
                db.execute('''CREATE TRIGGER IF NOT EXISTS turns_fts_insert AFTER INSERT ON turns BEGIN
                    INSERT INTO turns_fts(rowid,question,answer) VALUES(new.id,new.question,new.answer); END''')
                db.execute('''CREATE TRIGGER IF NOT EXISTS turns_fts_delete AFTER DELETE ON turns BEGIN
                    INSERT INTO turns_fts(turns_fts,rowid,question,answer) VALUES('delete',old.id,old.question,old.answer); END''')
                db.execute('''CREATE TRIGGER IF NOT EXISTS turns_fts_update AFTER UPDATE ON turns BEGIN
                    INSERT INTO turns_fts(turns_fts,rowid,question,answer) VALUES('delete',old.id,old.question,old.answer);
                    INSERT INTO turns_fts(rowid,question,answer) VALUES(new.id,new.question,new.answer); END''')
                db.execute("INSERT INTO turns_fts(turns_fts) VALUES('rebuild')")
        if current < 2:
            for sql in CHAT_ROUTES:
                db.execute(sql)
        db.execute(f'PRAGMA user_version={VERSION}')
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _private_open(path, flags, *, nofollow=False):
    path = os.fspath(path)
    flag = (getattr(os, 'O_NOFOLLOW', 0) or 0) if nofollow else 0
    def symlink():
        return OSError(errno.ELOOP, 'Refusing a database sidecar symlink', path)
    if nofollow and not flag and os.path.islink(path):
        raise symlink()
    fd = os.open(path, flags | flag, 0o600)
    try:
        if nofollow and not flag:
            if os.path.islink(path) or (os.name != 'nt' and not os.path.samestat(os.fstat(fd), os.stat(path, follow_symlinks=False))):
                raise symlink()
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, 0o600)
        elif os.name != 'nt':
            # POSIX without fchmod: only chmod the same opened inode. The primary
            # database may be an owner-managed symlink (the Pi installer links it).
            if not os.path.samestat(os.fstat(fd), os.stat(path)):
                raise OSError(errno.EAGAIN, 'Database path changed while opening', path)
            os.chmod(path, 0o600)
        # Windows does not implement POSIX file modes/ACLs via fchmod; creation
        # uses 0600 and the owner directory's ACL governs access to all sidecars.
    finally:
        os.close(fd)


def connect(path, *, timeout=2):
    # Create privately without changing the process-wide umask (other threads
    # may be creating unrelated files). SQLite sidecars inherit DB permissions.
    if str(path) != ':memory:':
        _private_open(path, os.O_CREAT | os.O_RDWR)
    db = sqlite3.connect(path, timeout=timeout, factory=Connection)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        migrate(db)
        if str(path) != ':memory:':
            for suffix in ('-wal', '-shm', '-journal'):
                try:
                    _private_open(str(path)+suffix, os.O_RDONLY, nofollow=True)
                except FileNotFoundError:
                    continue
        return db
    except BaseException:
        db.close()
        raise
