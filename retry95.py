"""Selective rereading for indexed extracts. All spans retain their parent citations."""

import re
import numpy as np
import spans94, select65, choice79


def alternatives(q, rows):
    query = set(choice79.terms(q))
    snips = []
    for rank, row in enumerate(rows[1:13], 1):
        body = row[-1]
        best = None
        for m in re.finditer(r"[^.!?]+[.!?]*", body):
            text = m[0].strip()
            if not text:
                continue
            overlap = len(query.intersection(choice79.terms(text)))
            if best is None or overlap > best[0]:
                best = overlap, text
        if best:
            score = best[0] / max(1, len(query)) + 1 / (1 + rank)
            snips.append((score, (*row[:-1], best[1])))
    return [r for _, r in sorted(snips, key=lambda pair: -pair[0])[:6]]


def scores(batch):
    original, hits, x = batch
    if not hits:
        return original, None
    values = select65.predict(x, spans94.load())
    idx = values.argmax()
    return hits[idx], float(values[idx])


def retry(net, q, rows, first, score):
    if score is None or score >= 1 or len(rows) < 2:
        return None, None
    # Keep a strong retrieval candidate separate when the first pass chose another paragraph.
    other = rows[:1] if first[2] != rows[0] else alternatives(q, rows)
    return scores(spans94.candidates(net, q, other))


def decide(first, score, other, other_score):
    if other_score is not None and other_score > score + 1.5:
        return other
    return first
