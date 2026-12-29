"""Learned passage ranking on top of the original 12-document shortlist."""

from pathlib import Path
from functools import lru_cache
import numpy as np
from evidence16 import search, terms, INDEX, words

MODEL = Path(__file__).resolve().parent / "models/Grove-Passage-v0.17.npz"


def features(q, rows):
    t = terms(q)
    s = set(t)
    out = []
    for i, (score, coverage, title, body, _) in enumerate(rows):
        w = words(body)
        head = set(words(title))
        b = set(w)
        counts = [w.count(x) for x in t]
        f = [
            score,
            coverage,
            1 / (1 + i),
            len(w) / 150,
            len(head) / 5,
            len(s & head) / len(t),
            len(s & b) / len(t),
            min(counts),
            sum(counts) / len(t),
        ]
        for k in (2, 3):
            grams = set(zip(*(w[j:] for j in range(k)), strict=False))
            f.append(
                sum(tuple(t[j : j + k]) in grams for j in range(len(t) - k + 1))
                / max(1, len(t) - k + 1)
            )
        for length in (8, 24, 48):
            f.append(
                max(
                    len(s.intersection(w[j : j + length]))
                    for j in range(0, len(w), length // 2)
                )
                / len(t)
                if w
                else 0
            )
        out.append(f)
    return np.array(out, dtype="f")


@lru_cache(1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def rerank(q, rows):
    if len(rows) < 2:
        return rows
    w = weights()
    x = (features(q, rows) - w["mu"]) / w["std"]
    scores = np.maximum(0, x @ w["a"] + w["b"]) @ w["c"]
    return [rows[i] for i in np.argsort(-scores, kind="stable")]


def ranked(q, path=INDEX):
    return rerank(q, search(q, path))
