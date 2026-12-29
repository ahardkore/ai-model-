"""Local tree scoring of answer transfer candidates."""

from collections import Counter
from functools import lru_cache
from pathlib import Path
import numpy as np
from choice09 import words, STOP
from evaluate08 import normalize
from relation49 import parse

MODEL = Path(__file__).resolve().parent / "models/Grove-Select-v0.65.npz"


def features(q, rows, sims):
    u = words(q)
    a = set(u) - STOP
    kind, r, y = parse(q)
    labels = [normalize(row["value"]) for row in rows]
    counts = Counter(labels)
    top = max(sims)
    out = []
    for i, (row, s, label) in enumerate(zip(rows, sims, labels, strict=False)):
        t = row["subject"]
        v = words(t)
        b = set(v) - STOP
        other, rel, years = parse(t)
        answer = set(words(label))
        common = len(a & b)
        x = [
            s,
            top - s,
            i,
            counts[label],
            label == labels[0],
            len(answer),
            bool(answer & a),
            len(answer & b),
            any(c.isdigit() for c in label),
            len(u),
            len(v),
            len(a - b),
            len(b - a),
            common,
            common / max(1, len(a | b)),
            kind == other,
            bool(kind),
            bool(other),
            len(r & rel),
            len(r - rel),
            len(rel - r),
            y == years,
            bool(y),
            bool(years),
        ]
        for n in (1, 2, 3):
            x.extend([u[:n] == v[:n], u[-n:] == v[-n:]])
        for k in ("who", "time", "place", "count"):
            x.extend([kind == k, other == k])
        out.append(x)
    return np.array(out, dtype="f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def predict(x, model=None):
    m = load() if model is None else model
    trees = np.arange(len(m["left"]))[:, None]
    idx = np.zeros((len(trees), len(x)), int)
    for _ in range(6):
        test = (
            x[np.arange(len(x)), m["feature"][trees, idx]] <= m["threshold"][trees, idx]
        )
        idx = np.where(test, m["left"][trees, idx], m["right"][trees, idx])
    return m["value"][trees, idx].sum(0) + m["bias"]


def shortlist(q, lex, dense):
    unique = {}
    for item in dense + lex:
        unique.setdefault(item[0]["s"], item)
    items = sorted(unique.values(), key=lambda x: -x[2])[:16]
    x = features(q, [item[0] for item in items], [item[2] for item in items])
    return items, predict(x)


def pick(items, logits, w):
    return max(zip(items, logits, strict=False), key=lambda pair: pair[1] + w * pair[0][1])[0]
