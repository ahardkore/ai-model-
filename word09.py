"""Transfer arithmetic templates mined from training rationales. No code execution."""

from fractions import Fraction
from functools import lru_cache
import re
import numpy as np
from choice09 import ROOT, encode, unit
from word07 import SMALL

MODEL = ROOT / "Grove-Word-v0.9.npz"


def parse(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower())
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+|[%$?]", text)
    nums = []
    positions = []
    for i, w in enumerate(tokens):
        if w[0].isdigit() or w in SMALL:
            if len(w) > 14:
                return None
            n = Fraction(SMALL.get(w, w))
            if tokens[i + 1 : i + 2] in (["%"], ["percent"]):
                n /= 100
            if len(nums) == 8:
                return None
            positions.append(i)
            nums.append(n)
    if not nums:
        return None
    return nums, tokens, positions


def embedding(parsed):
    nums, tokens, pos = parsed
    clean = ["number" if i in pos else w for i, w in enumerate(tokens)]
    parts = [encode(clean[:160])[0] * 1.7, encode(clean[-13:])[0]]
    for i, n in zip(pos, nums, strict=False):
        parts.extend(
            [
                encode(clean[max(0, i - 3) : i] + clean[i + 1 : i + 4])[0],
                np.array(
                    [
                        float(n.denominator > 1),
                        float(n == 1),
                        float(n < 1),
                        float("%" in tokens[i + 1 : i + 2]),
                    ]
                )
                * 0.6,
            ]
        )
    return unit(np.concatenate(parts).astype("f"))


def calculate(program, numbers):
    # Stack machine limited to rational arithmetic, variables, and literal constants.
    stack = []
    for token in program.split():
        if token in ("+", "-", "*", "/"):
            y, b = stack.pop()
            x, a = stack.pop()
            if token == "+":
                v = x + y
            elif token == "-":
                v = x - y
            elif token == "*":
                v = x * y
            elif not y:
                return None
            else:
                v = x / y
            if max(v.numerator.bit_length(), v.denominator.bit_length()) > 128:
                return None
            stack.append((v, f"({a}{token}{b})"))
        else:
            v = numbers[int(token[1:])] if token.startswith("x") else Fraction(token)
            stack.append((v, str(v) if v.denominator == 1 else f"({v})"))
    return stack[0]


@lru_cache(maxsize=1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return {n: (f[f"v{n}"], f[f"p{n}"].tolist()) for n in range(1, 9) if f"v{n}" in f}


def predict(text):
    parsed = parse(text)
    if not parsed or len(parsed[0]) not in load():
        return None
    numbers = parsed[0]
    matrix, templates = load()[len(numbers)]
    scores = np.einsum("ij,j->i", matrix, embedding(parsed)) / 127
    votes = {}
    best = {}
    for idx in np.argsort(-scores)[:32]:
        result = calculate(templates[idx], numbers)
        if not result:
            continue
        value, expression = result
        weight = np.exp(18 * (float(scores[idx]) - 1))
        if value <= 0:
            weight *= 0.025
        if value.denominator != 1:
            weight *= 0.035
        votes[value] = votes.get(value, 0) + weight
        best.setdefault(value, expression)
    if not votes:
        return None
    answer = max(votes, key=votes.get)
    return answer, best[answer]


def respond(text):
    prediction = predict(text)
    if not prediction:
        return "Use /program with one to eight quantities. No matching arithmetic template."
    value, expression = prediction
    return (
        f"Estimated answer: {value} · Inferred calculation: {expression}. Check the interpretation."
    )
