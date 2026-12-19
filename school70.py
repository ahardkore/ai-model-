"""Arithmetic transfer with learned quantity comparisons and question roles."""

from collections import Counter
from functools import lru_cache
from pathlib import Path
import hashlib
import numpy as np
import math68, program10

MODEL = Path(__file__).resolve().parent / "models/Grove-School-v0.70.npz"
WEIGHTS = {"a": 0.42, "b": 0.33, "c": 0.25}


def roles(t, nums):
    pos = [i for i, w in enumerate(t) if w == "#"]
    out = Counter()

    def add(s):
        out[
            int.from_bytes(
                hashlib.blake2s(s.encode(), digest_size=4).digest(), "little"
            )
            % 16384
        ] += 1

    last = max(
        (i for i, w in enumerate(t) if w in ("how", "what", "find", "calculate")),
        default=len(t),
    )
    for w in t[last : last + 12]:
        add("ask " + w)
    for i, p in enumerate(pos):
        for k in (-2, -1, 1, 2):
            if 0 <= p + k < len(t):
                add(f"{i}:{k}:{t[p+k]}")
        unit = t[p + 1 : p + 2]
        if unit and unit[0] in t[last:]:
            add(f"asked{i}")
        if nums[i] == 1:
            add(f"one{i}")
        for j in range(i):
            if t[pos[j] + 1 : pos[j] + 2] == unit:
                add(f"same{i}{j}")
            a, b = nums[i], nums[j]
            add(f"order{i}{j}{a>b}")
            if min(a, b) > 1 and max(a, b) % min(a, b) == 0:
                add(f"div{i}{j}")
    return out


def bags(t, n, vocab):
    return {"a": math68.features(t, vocab), "b": math68.cues(t), "c": roles(t, n)}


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
    t, nums = math68.parse(text)
    if not 1 <= len(nums) <= 7:
        return program10.predict(text)
    m = load()
    sim = 0
    for prefix, bag in bags(t, nums, m["vocab"]).items():
        x = np.zeros_like(m[prefix + "idf"])
        for k, v in bag.items():
            x[k] = v**0.5
        x *= m[prefix + "idf"]
        x /= max(np.linalg.norm(x), 1e-8)
        sim += WEIGHTS[prefix] * np.add.reduceat(
            x[m[prefix + "idx"]] * m[prefix + "values"], m[prefix + "starts"]
        )
    sim *= np.where(m["sizes"] == len(nums), 1, 0.32)
    score = (sim + sim**2) @ m["coeff"]
    votes = Counter()
    sol = {}
    for i in np.argsort(-score):
        if score[i] <= 0:
            break
        try:
            v, e = math68.execute(m["codes"][i], nums)
        except (IndexError, ZeroDivisionError):
            continue
        code = m["codes"][i]
        if code in ("- number0 number1", "- number1 number0") and v < 0:
            v, e = -v, f"(-{e})"
        if (
            code in ("/ number0 number1", "/ number1 number0")
            and v > 0
            and v < 1
            and 1 % v == 0
            and all(n.denominator == 1 for n in nums)
        ):
            v, e = 1 / v, f"(1 / {e})"
        weight = score[i] ** 2
        if v < 0:
            weight *= 0.01
        if v.denominator != 1 and all(n.denominator == 1 for n in nums):
            weight *= 0.15
        votes[v] += weight
        sol.setdefault(v, e)
    if not votes:
        return program10.predict(text)
    best = max(votes, key=votes.get)
    return best, sol[best]
