"""Retrieve reference prose rather than quiz answers."""

from contextlib import closing
from pathlib import Path
import sqlite3, tempfile, re
import reference85, evidence16, library47, cross74, mobile20, book81

INDEX = Path(__file__).with_name("reference97.db")


def build(path=INDEX):
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d) / "index.db"
        with closing(sqlite3.connect(tmp)) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(title,body,source unindexed,tokenize='porter unicode61')"
            )
            for source in [evidence16.INDEX, library47.INDEX]:
                if not source.exists():
                    raise FileNotFoundError(source)
                with closing(sqlite3.connect(source)) as src:
                    db.executemany(
                        "INSERT INTO passages VALUES(?,?,?)",
                        src.execute("SELECT title,body,source FROM passages"),
                    )
            words, defs = reference85.data("nouns")
            names = {}
            for word, ids in words.items():
                for i in ids:
                    names.setdefault(i, []).append(word)
            db.executemany(
                "INSERT INTO passages VALUES(?,?,?)",
                (
                    (", ".join(ws[:4]), defs[i], "WordNet 3.0 · " + i)
                    for i, ws in names.items()
                ),
            )
            print(db.execute("SELECT count(*) FROM passages").fetchone()[0])
        tmp.replace(path)


def shortlist(q, path=INDEX):
    terms = [
        w
        for w in evidence16.terms(q)
        if w not in {"following", "name", "called", "known", "term", "word"}
    ]
    if not terms or not path.exists():
        return []
    with closing(sqlite3.connect(path)) as db:
        return db.execute(
            "SELECT CAST(title AS TEXT),body,source FROM passages WHERE passages MATCH ? ORDER BY bm25(passages,1.5,1,0) LIMIT 10",
            (" OR ".join('"' + w + '"' for w in terms),),
        ).fetchall()


def answer(q, rows):
    if not rows:
        return None, None
    texts = [f"{title}: {body}" for title, body, _ in rows]
    scores = cross74.scores(q, texts)
    ranked = [(*rows[i], texts[i]) for i in scores.argsort()[::-1]]
    hit = book81.read(mobile20.load(), q, ranked)
    return hit, float(max(scores))


if __name__ == "__main__":
    build()
