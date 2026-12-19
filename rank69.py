"""Candidate ranking for compact multi-step arithmetic. NumPy-only inference."""

from collections import Counter
from functools import lru_cache
import numpy as np
import program10, word09, select65

MODEL = word09.ROOT / "Grove-Steps-v0.69.npz"


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def features(q, rows):
    nums, tokens, positions = word09.parse(q)
    counts = Counter(v for v, _, _ in rows)
    units = [tokens[i + 1] if i + 1 < len(tokens) else "" for i in positions]
    rates = [
        bool(
            set(tokens[max(0, i - 3) : i + 4])
            & {
                "per",
                "each",
                "every",
                "daily",
                "weekly",
                "hour",
                "day",
                "week",
                "month",
                "year",
            }
        )
        for i in positions
    ]
    out = []
    for v, code, base in rows:
        stack = []
        pairs = []
        for token in code.split():
            if token not in program10.OPS:
                stack.append([int(token[1:])] if token.startswith("x") else [])
            else:
                b, a = stack.pop(), stack.pop()
                pairs.extend((i, j, token) for i in a for j in b)
                stack.append(a + b)
        x = [
            counts[v],
            len(set(units)),
            sum(rates),
            len(tokens),
            len(set(nums)),
            len(set(stack[0])),
            code.count("x"),
        ]
        for ops in ("+-", "*/"):
            ij = [(i, j) for i, j, op in pairs if op in ops]
            for pred in (
                lambda i, j: units[i] == units[j],
                lambda i, j: rates[i] or rates[j],
                lambda i, j: nums[i] < 1 or nums[j] < 1,
                lambda i, j: abs(i - j) == 1,
                lambda i, j: units[i] in tokens[-8:] and units[j] in tokens[-8:],
            ):
                x.append(sum(pred(i, j) for i, j in ij))
        out.append(base + x)
    return np.asarray(out, dtype="f")


def prior(rows):
    w = program10.weights()
    x = np.asarray([r[2] for r in rows], dtype="f")
    z = np.clip((x - w["mean"]) / w["std"], -5, 5)
    for layer in (0, 2):
        z = np.maximum(z @ w[f"{layer}.weight"].T + w[f"{layer}.bias"], 0)
    return (z @ w["4.weight"].T).ravel()


def scores(q, rows):
    return select65.predict(features(q, rows), load())


def predict(q):
    exact = program10.solve(q)
    if exact:
        return exact
    rows = program10.candidates(q)
    if not rows:
        return None
    idx = (scores(q, rows) + 0.5 * prior(rows)).argmax()
    return word09.calculate(rows[idx][1], word09.parse(q)[0])


def respond(q):
    try:
        result = predict(q)
    except ZeroDivisionError as e:
        return str(e)
    if not result:
        return "Use /steps69 with a word problem containing up to eight quantities."
    return f"Estimated answer: {result[0]} · Inferred calculation: {result[1]}. Check the interpretation."
