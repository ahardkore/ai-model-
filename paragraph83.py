"""Lazy paragraph index with book-scoped invalidation."""

import sqlite3, re
from contextlib import closing
import books


def index(db, session, book):
    db.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS paragraphs83 USING fts5(book UNINDEXED,seq UNINDEXED,label UNINDEXED,body,tokenize='porter unicode61')"
    )
    db.execute("CREATE TABLE IF NOT EXISTS indexed83(book INTEGER PRIMARY KEY)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS remove83 AFTER DELETE ON books BEGIN
        DELETE FROM paragraphs83 WHERE book=old.id;
        DELETE FROM indexed83 WHERE book=old.id; END""")
    missing = db.execute(
        "SELECT id FROM books WHERE session=? AND (? IS NULL OR id=?) AND id NOT IN (SELECT book FROM indexed83)",
        (session, book, book),
    ).fetchall()
    for (num,) in missing:
        if not db.execute(
            "INSERT OR IGNORE INTO indexed83 VALUES (?)", (num,)
        ).rowcount:
            continue
        chunks = db.execute(
            "select seq,label,body from book_text where session=? and book=? order by seq",
            (session, num),
        )
        db.executemany(
            "INSERT INTO paragraphs83 VALUES (?,?,?,?)",
            ((num, *row) for row in joined(chunks)),
        )


def joined(chunks):
    """Carry a trailing fragment across a chunk boundary, never across labels."""
    carry = ""
    previous = None
    first = last = 0

    def span(a, b):
        return a if a == b else f"{a}–{b}"

    for seq, label, text in chunks:
        if previous != label or seq != last + 1 or len(carry) >= 1600:
            if carry.strip():
                yield span(first, last), previous, carry.strip()
            carry = ""
        boundary = len(carry)
        body = carry + text
        offset = 0
        for m in re.finditer(r"\n[ \t\r]*\n", body):
            p = body[offset : m.start()]
            start = offset + len(p) - len(p.lstrip())
            end = offset + len(p.rstrip())
            if p.strip():
                yield span(
                    first if start < boundary else seq, last if end <= boundary else seq
                ), label, p.strip()
            offset = m.end()
        carry = body[offset:]
        previous = label
        last = seq
        if offset + len(carry) - len(carry.lstrip()) >= boundary:
            first = seq
    if carry.strip():
        yield span(first, last), previous, carry.strip()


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
            """SELECT b.name,t.book,t.seq,t.label,t.body FROM paragraphs83 t JOIN books b ON b.id=t.book
        WHERE paragraphs83 MATCH ? AND b.session=? AND (? IS NULL OR b.id=?) ORDER BY rank LIMIT 24""",
            (" OR ".join(map(books.concept, words)), session, book, book),
        ).fetchall()
