"""Rerank up to 40 FTS candidates with pretrained sentence and word alignment."""

from functools import lru_cache
import numpy as np
from choice09 import encode, words, STOP
import packs08


@lru_cache(maxsize=2048)
def representation(text):
    tokens = words(text)[:64]
    content = [w for w in tokens if w not in STOP] or tokens
    v, m = encode(content)
    return v, m, set(content), tokens[:2]


def related(db, q):
    rows = packs08.related(db, q, limit=40)
    a, A, terms, prefix = representation(q)

    def rank(row):
        b, B, other, head = representation(row["subject"])
        sim = A @ B.T
        aligned = (sim.max(0).mean() + sim.max(1).mean()) / 2
        overlap = len(terms & other) / max(1, len(terms | other))
        return 0.45 * (a @ b) + 0.25 * aligned + 0.25 * overlap + 0.05 * (prefix == head)

    return sorted(rows, key=rank, reverse=True)[:3]
