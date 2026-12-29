"""Rank executable arithmetic hypotheses; only NumPy and local resources at runtime."""

from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
import math
import numpy as np
import word09
from quantities10 import solve

MODEL = word09.ROOT / "Grove-Program-v0.10.npz"
OPS = "+-*/"
CUES = (
    "left remaining remain rest still",
    "more greater extra additional",
    "less fewer lost spent gave away sold",
    "total together altogether combined sum",
    "each every per apiece",
    "average mean",
    "twice double",
    "half",
    "percent %",
    "difference than",
    "cost price $ paid",
    "time hours minutes seconds",
    "days weeks months year",
    "equal equally evenly split divided",
    "times",
    "another also plus",
    "need needs required enough",
    "profit earned earn makes",
    "altogether total all",
    "rate speed miles",
    "number many much",
)


def basic(n):
    if n < 2:
        return
    for op in OPS:
        expr = "x0"
        for i in range(1, n):
            expr += f" x{i} {op}"
        yield expr
    if n == 2:
        yield "x1 x0 -"
        yield "x1 x0 /"
    if n == 3:
        for i in range(3):
            a, b = [j for j in range(3) if j != i]
            for op in "+*":
                for end in OPS:
                    yield f"x{a} x{b} {op} x{i} {end}"


def pool(parsed, bank):
    nums, tokens, pos = parsed
    n = len(nums)
    matrix, templates = bank.get(n, (None, []))
    matches = defaultdict(list)
    if templates:
        scores = np.einsum("ij,j->i", matrix, word09.embedding(parsed)) / 127
        for i in np.argsort(-scores):
            matches[templates[i]].append(float(scores[i]))
    candidates = dict.fromkeys(basic(n))
    # Ties must be broken by template, never by gold value or original example order.
    common = sorted(matches, key=lambda k: (-len(matches[k]), k))[:40]
    candidates.update(dict.fromkeys(common + list(matches)[:25]))
    return candidates, matches


def describe(code, nums):
    # Collect statistics on each intermediate, not just the final result.
    stack = []
    costs = []
    order = []
    literals = []
    ops = []
    roles = np.zeros((4, 6), "f")
    for tok in code.split():
        if tok.startswith("x"):
            i = int(tok[1:])
            stack.append((nums[i], i))
            order.append(i)
        elif tok not in OPS:
            stack.append((Fraction(tok), -1))
            literals.append(tok)
        else:
            b, j = stack.pop()
            a, i = stack.pop()
            ops.append(tok)
            if tok == "+":
                v = a + b
            elif tok == "-":
                v = a - b
            elif tok == "*":
                v = a * b
            elif b:
                v = a / b
            else:
                return None
            if max(v.numerator.bit_length(), v.denominator.bit_length()) > 128:
                return None
            for idx, reverse in ((i, False), (j, True)):
                if 0 <= idx < 4:
                    roles[
                        idx,
                        OPS.index(tok) if not reverse or tok in "+*" else (4 if tok == "-" else 5),
                    ] += 1
            costs.append((v < 0, v == 0, v.denominator != 1, v in (a, b), a == b, abs(v) > 10000))
            stack.append((v, -1))
    value = stack[0][0]
    size = abs(float(value))
    mx = float(max(nums))
    freq = Counter(order)
    features = [
        len(ops),
        len(literals),
        len(order) - len(nums),
        len(set(ops)),
        len(nums),
        sum(i > j for i, j in zip(order, order[1:], strict=False)),
        value.denominator != 1,
        value <= 0,
        value == 0,
        value in nums,
        value == 1,
        math.log1p(size),
        math.log1p(size) - math.log1p(mx),
        size > mx,
        size % 10 == 0,
        size % 5 == 0,
        *np.sum(costs, axis=0),
        *[ops.count(op) for op in OPS],
        *[ops[-1] == op for op in OPS],
        *[str(k) in literals for k in (1, 2, 3, 7, 12, 60, 100)],
        *[freq[i] for i in range(4)],
        *roles.ravel(),
    ]
    return value, features


def candidates(text, bank=None):
    parsed = word09.parse(text)
    if not parsed:
        return []
    nums, tokens, positions = parsed
    codes, matches = pool(parsed, word09.load() if bank is None else bank)
    token_set = set(tokens)
    cues = [bool(token_set.intersection(group.split())) for group in CUES]
    numeric = [float(n) for n in nums[:4]] + [0.0] * 4
    context = [
        len(tokens) / 50,
        *cues,
        *[math.log1p(n) for n in numeric[:4]],
        *[0 < n < 1 for n in numeric[:4]],
        *[n == 1 for n in numeric[:4]],
    ]
    for i in range(4):
        window = (
            set(tokens[max(0, positions[i] - 2) : positions[i] + 3])
            if i < len(positions)
            else set()
        )
        context.extend(
            bool(window.intersection(c.split()))
            for c in (
                "each per every",
                "more less fewer",
                "% percent half twice",
                "hours minutes days weeks",
                "$ cost paid",
            )
        )
    out = []
    peak = max((values[0] for values in matches.values()), default=0)
    for code in codes:
        result = describe(code, nums)
        if result is None:
            continue
        answer, features = result
        votes = matches.get(code, [])
        top = votes[0] if votes else 0
        prior = [
            math.log1p(len(votes)),
            top,
            top - peak,
            sum(math.exp(18 * (v - peak)) for v in votes[:12]),
            float(bool(votes)),
        ]
        out.append((answer, code, features + prior + context))
    return out


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def predict(text):
    exact = solve(text)
    if exact:
        return exact
    rows = candidates(text)
    if not rows:
        return None
    w = weights()
    x = np.array([row[2] for row in rows], dtype="f")
    z = np.clip((x - w["mean"]) / w["std"], -5, 5)
    for layer in (0, 2):
        z = np.maximum(z @ w[f"{layer}.weight"].T + w[f"{layer}.bias"], 0)
    scores = (z @ w["4.weight"].T).ravel()
    best = rows[int(scores.argmax())]
    return word09.calculate(best[1], word09.parse(text)[0])


def respond(text):
    try:
        result = predict(text)
    except ZeroDivisionError as exc:
        return str(exc)
    if not result:
        return "Use /program with one to eight quantities. No matching arithmetic template."
    value, expr = result
    return f"Estimated answer: {value} · Inferred calculation: {expr}. Check the interpretation."
