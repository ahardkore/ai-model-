"""Joint reranker for contiguous answer candidates. NumPy only at inference."""

from functools import lru_cache
import numpy as np
import extract09, extract10
from choice09 import ROOT, words, STOP

MODEL = ROOT / "Grove-Span-v0.18.npz"
K = 32


def candidates(body, q):
    if not q.strip():
        raise ValueError("Enter a question")
    spans, x = extract09.encode(body, q)
    hidden, heads = extract09.weights()
    a = extract10.neural(x, extract10.weights())
    b = np.tanh(x @ hidden) @ heads
    scores = 0.75 * a + 0.25 * b
    n = len(spans)
    grid = np.full((min(n, 16), n), -np.inf)
    for d in range(len(grid)):
        grid[d, : n - d] = scores[: n - d, 0] + scores[d:, 1] - 0.08 * d
    k = min(K, sum(n - d for d in range(len(grid))))
    idx = np.argpartition(-grid.ravel(), k - 1)[:k]
    idx = idx[np.argsort(-grid.ravel()[idx])]
    starts = idx % n
    ends = starts + idx // n
    tokens = [body[i:j] for i, j in spans]
    ask = words(q)
    terms = set(ask) - STOP
    kind = [
        w in ask[:3]
        for w in (
            "how",
            "many",
            "much",
            "when",
            "year",
            "who",
            "where",
            "what",
            "which",
            "why",
        )
    ]
    f = []
    pairs = []
    for i, j in zip(starts, ends, strict=False):
        left = tokens[i - 1] if i else ""
        right = tokens[j + 1] if j + 1 < n else ""
        t = tokens[i : j + 1]
        v = [s.lower() for s in t]
        pairs.append((spans[i][0], spans[j][1]))
        row = [
            j - i,
            i / n,
            len(t) == 1,
            len(t) == 2,
            t[0][0].isupper(),
            t[-1][0].isupper(),
            left.istitle(),
            right.istitle(),
            left in ("(", ",", ":"),
            right in (")", ",", "."),
            v[0] in STOP,
            v[-1] in STOP,
            any(w.isdigit() for w in t),
            sum(w.istitle() for w in t) / len(t),
            sum(w in terms for w in v) / len(t),
            sum(w in STOP for w in v) / len(t),
            any(w in ".;!?" for w in t),
            "," in t,
            "and" in v,
            "of" in v,
            t.count("(") - t.count(")"),
            *kind,
        ]
        for z in (scores, a, b):
            row.extend(
                [
                    z[i, 0],
                    z[j, 1],
                    z[i, 0] - z[:, 0].max(),
                    z[j, 1] - z[:, 1].max(),
                    z[i, 0] + z[j, 1],
                    z[i, 0] - z[i : j + 1, 0].max(),
                    z[j, 1] - z[i : j + 1, 1].max(),
                ]
            )
        f.append(row)
    return pairs, np.asarray(f, dtype="f")


@lru_cache(1)
def weights():
    with np.load(MODEL, allow_pickle=False) as data:
        return dict(data)


def pick(x):
    w = weights()
    x = np.clip((x - w["mu"]) / w["std"], -5, 5)
    return int((np.maximum(0, x @ w["a"] + w["b"]) @ w["c"]).argmax())


def select(body, question):
    pairs, x = candidates(body, question)
    start, end = pairs[pick(x)]
    return body[start:end], body[max(0, start - 100) : end + 100].strip()


def respond(text):
    body, sep, q = text.rpartition("|")
    if not sep or not body.strip() or not q.strip():
        return "Use /extract passage | question"
    if len(text) > 32768:
        return "Use /findanswer for long documents."
    value, quote = select(body.strip(), q.strip())
    return f"{value} — “{quote}”"
