"""Lexical and semantic evidence scoring on a Porter FTS shortlist."""

import numpy as np
from functools import lru_cache
import evidence33, evidence16
from choice09 import words, encode, ROOT

MODEL = ROOT / "Grove-Hybrid-v0.42.npz"


def features(q, rows):
    t = evidence16.terms(q)
    s = set(t)
    v, a = encode(t)
    out = []
    for i, (_, body) in enumerate(rows):
        w = words(body)
        content = [x for x in w if x not in evidence16.IGNORE][:300]
        u, b = encode(content)
        alignment = (a @ b.T).max(1)
        coverage = len(s.intersection(w)) / len(t)
        f = [
            1 / (1 + i),
            np.log1p(i),
            len(w) / 150,
            coverage,
            v @ u,
            alignment.mean(),
            alignment.min(),
            (alignment > 0.7).mean(),
        ]
        for size in (10, 25, 60):
            f.append(
                max(
                    (
                        len(s.intersection(w[j : j + size]))
                        for j in range(0, len(w), size // 2)
                    ),
                    default=0,
                )
                / len(t)
            )
        for seq in (content, w):
            pairs = set(zip(seq, seq[1:], strict=False))
            f.append(sum(p in pairs for p in zip(t, t[1:], strict=False)) / max(1, len(t) - 1))
        counts = [content.count(x) for x in t]
        f.extend([min(counts), sum(counts) / len(t)])
        out.append(f)
    return np.array(out, dtype="f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return f["weights"]


def rank(q, rows):
    if len(rows) < 2 or not evidence16.terms(q):
        return rows
    return [rows[i] for i in np.argsort(-(features(q, rows) @ load()), kind="stable")]


def manual(q):
    return rank(q, evidence33.manual(q, limit=12))


def respond(q):
    return (
        "\n\n".join(f"{ref}\n{text}" for ref, text in manual(q)[:2])
        or "No matching manual excerpts."
    )
