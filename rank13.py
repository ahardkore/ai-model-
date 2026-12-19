"""Question transfer with lexical, semantic and answer agreement features."""

from functools import lru_cache
from pathlib import Path
from collections import Counter
import numpy as np
from choice09 import words, STOP
from retrieval09 import representation
import packs08

MODEL = Path(__file__).resolve().parent / "models/Grove-Rank-v0.13.npz"


def candidates(db, q, limit=40):
    terms = list(dict.fromkeys(w for w in words(q) if w not in STOP))[:16]
    if not terms:
        return []
    query = "subject : (" + " OR ".join('"' + w + '"' for w in terms) + ")"
    return list(
        db.execute(
            "SELECT f.* FROM terms JOIN facts f ON f.rowid=terms.rowid WHERE terms MATCH ? AND f.pack='nq' ORDER BY bm25(terms,1,0,0) LIMIT ?",
            (query, limit),
        )
    )


def features(q, rows):
    a, A, x, _ = representation(q)
    u = words(q)
    counts = Counter(r["v"] for r in rows)
    out = []
    for i, r in enumerate(rows):
        b, B, y, _ = representation(r["subject"])
        v = words(r["subject"])
        m = A @ B.T
        f = [
            a @ b,
            1 / (i + 1),
            np.log1p(counts[r["v"]]),
            len(x & y) / max(1, len(x | y)),
            len(x - y),
            len(y - x),
            bool(set(words(r["value"])) & x),
        ]
        for k in (1, 2, 3):
            f.extend([u[:k] == v[:k], u[-k:] == v[-k:]])
        for axis in (0, 1):
            z = m.max(axis)
            f.extend([z.min(), z.mean(), np.mean(z > 0.95), np.mean(z > 0.6)])
        for tokens in (u, v):
            f.extend(
                [
                    tokens[:1] == [t]
                    for t in ("who", "what", "where", "when", "how", "which")
                ]
            )
        out.append(f)
    return np.asarray(out, dtype="f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as data:
        return dict(data)


def related(db, q):
    return rank(q, candidates(db, q))


def rank(q, rows):
    if not rows:
        return []
    w = load()
    x = (features(q, rows) - w["mu"]) / w["std"]
    scores = np.maximum(0, x @ w["a"] + w["b"]) @ w["c"]
    return [rows[i] for i in np.argsort(-scores)[:3]]
