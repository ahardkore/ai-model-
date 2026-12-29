"""Contextual residual on a frozen v0.18 reader."""

import numpy as np
from functools import lru_cache
import extract18
from choice09 import ROOT, words, STOP, encode
from extract06 import WORDS

MODEL = ROOT / "Grove-Context-v0.19.npz"


def features(body, q, pairs, x):
    w = extract18.weights()
    z = np.clip((x - w["mu"]) / w["std"], -5, 5)
    prior = np.maximum(0, z @ w["a"] + w["b"]) @ w["c"]
    tokens = list(WORDS.finditer(body))
    text = [t.group().lower() for t in tokens]
    left = {t.start(): i for i, t in enumerate(tokens)}
    right = {t.end(): i for i, t in enumerate(tokens)}
    question = words(q)[:48]
    content = [t for t in question if t not in STOP] or question or [""]
    _, Q = encode(content)
    _, V = encode(text)
    sim = V @ Q.T
    # Include left/right alignment separately: argument order matters.
    start = np.array([left[i] for i, j in pairs])
    end = np.array([right[j] for i, j in pairs])
    n = len(text)
    columns = [prior, prior - prior.max()]

    def add(m):
        columns.extend(
            [m.mean(1), m.min(1), m.max(1), m[:, 0], m[:, -1], (m > 0.95).mean(1)]
        )

    for width in (3, 12, 32):
        pad = np.pad(sim, ((width, width), (0, 0)))
        a = pad[start[:, None] + np.arange(width)].max(1)
        b = pad[end[:, None] + width + 1 + np.arange(width)].max(1)
        add(a)
        add(b)
        add(np.maximum(a, b))
    inner = np.stack([sim[i : j + 1].max(0) for i, j in zip(start, end, strict=False)])
    add(inner)
    for offset in range(3):
        for pos in [start - 1 - offset, end + 1 + offset]:
            v = sim[np.clip(pos, 0, n - 1)] * ((pos >= 0) & (pos < n))[:, None]
            columns.extend([v.max(1), v[:, 0], v[:, -1]])
    return prior, np.column_stack([x[:, :31], *columns]).astype("f")


@lru_cache(1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def pick(prior, x):
    w = weights()
    z = np.clip((x - w["mu"]) / w["std"], -5, 5)
    score = prior + np.maximum(0, z @ w["a"] + w["b"]) @ w["c"]
    i = prior.argmax()
    j = score.argmax()
    return int(j if score[j] - score[i] > w["threshold"] else i)


def select(body, question):
    pairs, x = extract18.candidates(body, question)
    start, end = pairs[pick(*features(body, question, pairs, x))]
    return body[start:end], body[max(0, start - 100) : end + 100].strip()


def respond(text):
    body, sep, q = text.rpartition("|")
    if not sep or not body.strip() or not q.strip():
        return "Use /extract passage | question"
    if len(text) > 32768:
        return "Use /findanswer for long documents."
    value, quote = select(body.strip(), q.strip())
    return f"{value} — “{quote}”"
