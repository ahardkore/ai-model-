"""Dilated residual span scorer. Training uses torch, deployed inference is NumPy."""

from functools import lru_cache
import numpy as np
import extract09
from choice09 import ROOT

MODEL = ROOT / "Grove-Extract-v0.10.npz"
OFFSETS = (1, 2, 4)


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as archive:
        return dict(archive)


def neural(x, w):
    def layer(name, a):
        return a @ w[name + ".weight"].T + w[name + ".bias"]

    h = np.tanh(layer("start", x))
    for i, d in enumerate(OFFSETS):
        p = np.pad(h, ((d, d), (0, 0)))
        h = h + np.tanh(layer(f"blocks.{i}", np.column_stack([p[: -2 * d], h, p[2 * d :]])))
    return layer("out", h)


def select(body, question):
    if not question.strip():
        raise ValueError("Enter a question")
    spans, x = extract09.encode(body, question)
    hidden, heads = extract09.weights()
    scores = 0.75 * neural(x, weights()) + 0.25 * (np.tanh(x @ hidden) @ heads)
    i, j = extract09.base.decode(scores)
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
