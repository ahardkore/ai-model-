"""Optional local dense candidate index. Resolve keys against the installed NQ pack."""

from pathlib import Path
from functools import lru_cache
import sys, numpy as np
import packs08, rank13
from retrieval09 import representation

INDEX = Path(__file__).resolve().parent / "models/nq28.npz"


def version(db):
    row = db.execute("select sha256 from packs where name='nq'").fetchone()
    return row[0] if row else None


def build(db, path=INDEX):
    digest = version(db)
    if not digest:
        raise ValueError("Install nq first")
    rows = list(
        db.execute("select s,subject from facts where pack='nq' order by rowid")
    )
    matrix = np.empty((len(rows), 256), dtype="f")
    for i, (_, q) in enumerate(rows):
        matrix[i] = representation(q)[0]
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as f:
        np.savez(
            f, sha=digest, keys=np.array([s.encode() for s, _ in rows]), matrix=matrix
        )
    tmp.replace(path)
    load.cache_clear()
    return len(rows)


@lru_cache(1)
def load(path, mtime):
    with np.load(path, allow_pickle=False) as f:
        return str(f["sha"]), f["keys"], f["matrix"]


def dense(db, q, path=INDEX):
    digest = version(db)
    if not digest or not path.is_file():
        return []
    expected, keys, matrix = load(path, path.stat().st_mtime_ns)
    if expected != digest or not len(keys):
        return []
    sim = matrix @ representation(q)[0]
    n = min(40, len(keys))
    idx = np.argpartition(-sim, n - 1)[:n]
    idx = idx[np.argsort(-sim[idx])]
    names = [keys[i].decode() for i in idx]
    rows = db.execute(
        "select * from facts where pack='nq' and s in (" + ",".join("?" * n) + ")",
        names,
    )
    by_key = {r["s"]: r for r in rows}
    return [by_key[s] for s in names if s in by_key]


def fuse(lex, semantic):
    if not semantic:
        return lex
    scores = {}
    rows = {}
    for weight, items in [(1, lex), (0.8, semantic)]:
        for i, row in enumerate(items):
            key = row["ref"]
            rows[key] = row
            scores[key] = scores.get(key, 0) + weight / (5 + i)
    return [rows[k] for k in sorted(scores, key=scores.get, reverse=True)[:40]]


def related(db, q):
    return rank13.rank(q, fuse(rank13.candidates(db, q), dense(db, q)))


if __name__ == "__main__":
    with packs08.connect(sys.argv[1] if len(sys.argv) > 1 else packs08.DEFAULT) as db:
        print(build(db))
