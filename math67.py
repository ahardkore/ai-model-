"""School arithmetic: retrieve similar language and bind a prefix program to new numbers."""

import re, hashlib, operator
from fractions import Fraction
from collections import Counter
from functools import lru_cache
from pathlib import Path
import numpy as np
import program10
from number_words import normalize_number_words

MODEL = Path(__file__).resolve().parent / "models/Grove-Arithmetic-v0.67.npz"
OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


def parse(text):
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", normalize_number_words(text).lower())
    t = re.findall(r"\d+(?:\.\d+)?|[a-z]+|[$%?]", text)
    nums = []
    for i, w in enumerate(t):
        if w[0].isdigit():
            nums.append(Fraction(w))
            t[i] = "#"
    return t, nums


def features(tokens, vocab):
    mask = {}
    pattern = []
    for t in tokens:
        pattern.append(t if t in vocab else mask.setdefault(t, "@" + str(len(mask))))
    out = Counter()
    for tag, seq in [("raw", tokens), ("structure", pattern)]:
        for n in range(1, 5):
            for i in range(len(seq) - n + 1):
                key = tag + " " + " ".join(seq[i : i + n])
                idx = (
                    int.from_bytes(
                        hashlib.blake2s(key.encode(), digest_size=4).digest(), "little"
                    )
                    % 65536
                )
                out[idx] += 1
    return out


def execute(code, nums):
    stack = []
    for token in reversed(code.split()):
        if token in OPS:
            a, x = stack.pop()
            b, y = stack.pop()
            stack.append((OPS[token](a, b), f"({x} {token} {y})"))
        else:
            v = nums[int(token[6:])] if token.startswith("number") else Fraction(token)
            stack.append((v, str(v) if v.denominator == 1 else f"({v})"))
    if len(stack) != 1:
        raise ValueError("Malformed expression")
    return stack[0]


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        m = dict(f)
    m["vocab"] = set(m["vocab"])
    return m


def predict(text):
    exact = program10.solve(text)
    if exact:
        return exact
    tokens, nums = parse(text)
    if not 1 <= len(nums) <= 7:
        return program10.predict(text)
    m = load()
    x = np.zeros(65536, dtype="f")
    for k, v in features(tokens, m["vocab"]).items():
        x[k] = v**0.5
    x *= m["idf"]
    x /= max(np.linalg.norm(x), 1e-8)
    sim = np.add.reduceat(x[m["idx"]] * m["values"], m["starts"])
    sim *= np.where(m["sizes"] == len(nums), 1, 0.46)
    votes = Counter()
    solutions = {}
    for i in np.argsort(-sim)[:35]:
        if sim[i] < 0.10:
            break
        try:
            value, expr = execute(m["codes"][i], nums)
        except (IndexError, ZeroDivisionError):
            continue
        weight = sim[i] ** 5
        if value < 0:
            weight *= 0.015
        if value.denominator != 1 and all(n.denominator == 1 for n in nums):
            weight *= 0.18
        votes[value] += weight
        solutions.setdefault(value, expr)
    if not votes:
        return program10.predict(text)
    best = max(votes, key=votes.get)
    return best, solutions[best]


def respond(text):
    try:
        hit = predict(text)
    except ZeroDivisionError as e:
        return str(e)
    if not hit:
        return "No matching arithmetic template."
    return f"Estimated answer: {hit[0]} · Inferred calculation: {hit[1]}. Check the interpretation."
