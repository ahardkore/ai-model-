"""Lazy paragraph index with book-scoped invalidation."""

import sqlite3, re
from contextlib import closing
import books


def index(db, session, book):
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS paragraphs81 USING fts5(book UNINDEXED,seq UNINDEXED,label UNINDEXED,body,tokenize='porter unicode61')"
    )
    db.execute("CREATE TABLE IF NOT EXISTS indexed81(book INTEGER PRIMARY KEY)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS remove81 AFTER DELETE ON books BEGIN
        DELETE FROM paragraphs81 WHERE book=old.id;
        DELETE FROM indexed81 WHERE book=old.id; END""")
    missing = db.execute(
        "SELECT id FROM books WHERE session=? AND (? IS NULL OR id=?) AND id NOT IN (SELECT book FROM indexed81)",
        (session, book, book),
    ).fetchall()
    for (num,) in missing:
        if not db.execute(
            "INSERT OR IGNORE INTO indexed81 VALUES (?)", (num,)
        ).rowcount:
            continue
        for seq, label, body in db.execute(
            "select seq,label,body from book_text where session=? and book=?",
            (session, num),
        ):
            db.executemany(
                "INSERT INTO paragraphs81 VALUES (?,?,?,?)",
                (
                    (num, seq, label, p.strip())
                    for p in re.split(r"\n\s*\n", body)
                    if p.strip()
                ),
            )


def candidates(path, session, q, book=None):
    words = list(
        dict.fromkeys(
            w for w in re.findall(r"\w+", q.casefold()) if w not in books.reader.STOP
        )
    )[:20]
    if not words:
        return []
    with closing(sqlite3.connect(path)) as db, db:
        if not db.execute("select 1 from sqlite_master where name='books'").fetchone():
            return []
        index(db, session, book)
        return db.execute(
            """SELECT b.name,t.book,t.seq,t.label,t.body FROM paragraphs81 t JOIN books b ON b.id=t.book
        WHERE paragraphs81 MATCH ? AND b.session=? AND (? IS NULL OR b.id=?) ORDER BY rank LIMIT 24""",
            (" OR ".join(map(books.concept, words)), session, book, book),
        ).fetchall()
