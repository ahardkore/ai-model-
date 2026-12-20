"""Rescore short science spans from a single packed MobileBERT inference."""

import re
from pathlib import Path
from functools import lru_cache
import numpy as np
import book81, choice79, select65

MODEL = Path(__file__).parent / "models/Grove-Spans-v0.94.npz"


class Capture:
    def __init__(self, net):
        self.tokenizer = net.tokenizer
        self.net = net
        self.scored = net.scored
        self.output = None

    def infer(self, q, context):
        self.output = self.net.infer(q, context)
        return self.output


def candidates(net, q, rows):
    reader = Capture(net)
    original = book81.read(reader, q, rows)
    if reader.output is None:
        return original, [], None
    start, end = reader.output
    base = 0
    pool = []
    budget = 381 - min(64, len(net.tokenizer.encode(q, add_special_tokens=False).ids))
    for rank, row in enumerate(rows[:6]):
        body = row[-1]
        doc = net.tokenizer.encode(body, add_special_tokens=False)
        n = len(doc.ids)
        if not n or n + base > budget:
            continue
        for d in range(min(n, 30)):
            scores = start[base : base + n - d] + end[base + d : base + n]
            for i in np.argsort(-scores)[:3]:
                pool.append(
                    (
                        float(scores[i]),
                        rank,
                        base + i,
                        base + i + d,
                        doc.offsets[i][0],
                        doc.offsets[i + d][1],
                    )
                )
        base += n
        if budget - base < 20:
            break
    assert base == len(start)
    pool.sort(key=lambda p: -p[0])
    hits = []
    x = []
    seen = set()
    query = set(choice79.terms(q))
    for score, rank, i, j, a, b in pool:
        row = rows[rank]
        body = row[-1]
        v = body[a:b]
        key = v.casefold().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        quote = body[max(0, a - 100) : b + 100].strip()
        hits.append((v, quote, row))
        terms = set(choice79.terms(v))
        x.append(
            [
                score,
                score - pool[0][0],
                start[i],
                end[j],
                rank,
                len(v),
                len(v.split()),
                j - i,
                len(terms),
                len(terms & query),
                key in q.lower(),
                len(set(choice79.terms(quote)) & query),
                bool(a and body[a - 1].isalnum()),
                bool(b < len(body) and body[b].isalnum()),
                bool(re.search(r"[,;:.!?]", v)),
                v[0].isupper(),
                v[-1].isdigit(),
                key.endswith("s"),
                a / max(1, len(body)),
                body.lower().count(key),
                sum(key in r[-1].lower() for r in rows[:6]),
                key in hits[0][0].lower(),
                hits[0][0].lower() in key,
            ]
        )
        if len(hits) == 24:
            break
    return original, hits, np.array(x, dtype="f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as z:
        return dict(z)


def choose(original, hits, x):
    if not hits:
        return original
    return hits[int(np.argmax(select65.predict(x, load())))]
