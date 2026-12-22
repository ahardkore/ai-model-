"""Persistent generations invalidate work accepted before a workspace clear."""
import database


def generation(db, session):
    row = db.execute('SELECT generation FROM session_generations WHERE session=?', (session,)).fetchone()
    return row[0] if row else 0


def current(path, session):
    from pathlib import Path
    if not Path(path).exists():
        return 0
    from contextlib import closing
    with closing(database.connect(path)) as db, db:
        return generation(db, session)


def advance(db, session):
    value = generation(db, session) + 1
    db.execute('INSERT OR REPLACE INTO session_generations VALUES (?,?)', (session, value))
