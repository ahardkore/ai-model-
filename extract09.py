"""Semantic boundary reader using the v0.6 span decoder and quantized Potion features."""

from functools import lru_cache
import numpy as np
import extract06 as base
from choice09 import words, unit, vector, ROOT

MODEL = ROOT / "Grove-Extract-v0.9.npz"


def encode(body, question):
    spans, prior = base.encode(body, question)
    text = [body[a:b].casefold() for a, b in spans]
    ask = words(question)[:64]
    q = [w for w in ask if w not in base.STOP] or ask or [""]
    Q = unit(np.stack([vector(t) for t in q]))
    V = unit(np.stack([vector(t) for t in text]))
    sim = V @ Q.T
    exact = np.array([w in q for w in text])
    maxima = sim.max(1)
    kind = unit(np.stack([vector(t) for t in ask[:3]] or [np.zeros(256, "f")]).sum(0))
    n = len(text)
    sent = np.zeros((n, 5), "f")
    start = 0
    for i, w in enumerate(text):
        if w in ".!?" or i == n - 1:
            section = slice(start, i + 1)
            aligned = sim[section].max(0)
            sent[section] = [
                aligned.mean(),
                aligned.min(),
                (aligned > 0.95).mean(),
                aligned[-1],
                aligned[0],
            ]
            start = i + 1
    best = sent.max(0)
    lexical = np.column_stack(
        [
            maxima,
            sim[:, 0],
            sim[:, -1],
            sim.mean(1),
            V @ kind,
            V @ unit(Q.sum(0)),
            [t in ask[:3] for t in text],
            [t in q[-2:] for t in text],
            [
                t in ("to", "for", "from", "as", "in", "on", "at", "by", "with", "of", "and", "the")
                for t in text
            ],
            [t in ("is", "was", "were", "are", "be", "became") for t in text],
        ]
    )
    pad = np.pad(lexical, ((1, 1), (0, 0)))
    pos = np.arange(n)
    context = []
    for width in (5, 14):
        left = np.maximum(0, pos - width)
        right = np.minimum(n, pos + width + 1)
        pref = np.vstack([np.zeros(len(q)), np.cumsum(np.maximum(sim, 0) ** 3, axis=0)])
        coverage = np.minimum(pref[right] - pref[left], 1)
        context.extend([coverage.mean(1), coverage.min(1), coverage[:, 0], coverage[:, -1]])
    gaps = np.where(exact, pos, -n)
    context.extend(
        [
            1 / (1 + pos - np.maximum.accumulate(gaps)),
            1 / (1 + np.minimum.accumulate(np.where(exact, pos, 2 * n)[::-1])[::-1] - pos),
        ]
    )
    return spans, np.column_stack(
        [prior, sent, sent - best, *(pad[j : j + n] for j in range(3)), *context]
    ).astype("f")


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return f["hidden"], f["heads"]


def select(body, question):
    if not question.strip():
        raise ValueError("Enter a question")
    spans, x = encode(body, question)
    hidden, heads = weights()
    i, j = base.decode(np.tanh(x @ hidden) @ heads)
    start, end = spans[i][0], spans[j][1]
    return body[start:end], body[max(0, start - 100) : end + 100].strip()


def respond(text):
    body, sep, q = text.rpartition("|")
    if not sep or not body.strip() or not q.strip():
        return "Use /extract passage | question"
    if len(text) > 32768:
        return "Use /findanswer for long documents."
    value, quote = select(body.strip(), q.strip())
    return f"{value} — “{quote}”"
