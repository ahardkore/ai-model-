"""Local paragraph BM25 + MiniLM retrieval for explicitly indexed books."""

import sqlite3
from contextlib import closing
import numpy as np
import paragraph83, semantic41, books


def build(path, session):
    with closing(sqlite3.connect(path)) as db, db:
        books.init(db)
        paragraph83.index(db, session, None)
        db.execute(
            "CREATE TABLE IF NOT EXISTS dense92(book INTEGER, passage INTEGER PRIMARY KEY, vector BLOB)"
        )
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS drop92 AFTER DELETE ON books BEGIN DELETE FROM dense92 WHERE book=old.id; END"
        )
        rows = db.execute(
            """SELECT t.rowid,t.book,t.body FROM paragraphs83 t JOIN books b ON b.id=t.book LEFT JOIN dense92 d ON t.rowid=d.passage WHERE b.session=? AND d.passage IS NULL ORDER BY length(t.body)""",
            (session,),
        )
        count = 0
        while batch := rows.fetchmany(24):
            vectors = semantic41.embed([r[2] for r in batch])
            db.executemany(
                "INSERT INTO dense92 VALUES(?,?,?)",
                (
                    (book, i, v.astype("<f4").tobytes())
                    for (i, book, _), v in zip(batch, vectors, strict=False)
                ),
            )
            count += len(batch)
        return count


def dense(path, session, q, book=None):
    with closing(sqlite3.connect(path)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='dense92'"
        ).fetchone():
            return []
        rows = db.execute(
            """SELECT d.passage,d.vector FROM dense92 d JOIN books b ON b.id=d.book WHERE b.session=? AND (? IS NULL OR b.id=?)""",
            (session, book, book),
        )
        top = []
        query = None
        while batch := rows.fetchmany(1024):
            if query is None:
                query = semantic41.embed([q])[0].astype("f")
            matrix = np.frombuffer(b"".join(v for _, v in batch), "<f4").reshape(
                len(batch), -1
            )
            scores = matrix @ query
            top.extend(
                (float(scores[i]), batch[i][0]) for i in np.argsort(-scores)[:24]
            )
            top = sorted(top, reverse=True)[:24]
        out = []
        for score, i in top:
            row = db.execute(
                """SELECT b.name,t.book,t.seq,t.label,t.body FROM paragraphs83 t JOIN books b ON b.id=t.book WHERE t.rowid=? AND b.session=? AND (? IS NULL OR b.id=?)""",
                (i, session, book, book),
            ).fetchone()
            if row:
                out.append((row, score))
        return out


def fuse(lex, semantic):
    scores = {}
    for group in (lex, [r for r, _ in semantic]):
        for i, row in enumerate(dict.fromkeys(group)):
            scores[row] = scores.get(row, 0) + 1 / (4 + i)
    return sorted(scores, key=scores.get, reverse=True)[:24]
