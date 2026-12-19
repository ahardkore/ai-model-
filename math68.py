from math67 import parse, execute, program10, features
from collections import Counter
from functools import lru_cache
from pathlib import Path
import hashlib, numpy as np

MODEL = Path(__file__).resolve().parent / "models/Grove-Arithmetic-v0.68.npz"


def cues(t):
    out = Counter()
    for i, w in enumerate(t):
        for n in (1, 2):
            key = " ".join(t[i : i + n])
            idx = (
                int.from_bytes(
                    hashlib.blake2s(key.encode(), digest_size=4).digest(), "little"
                )
                % 16384
            )
            out[idx] += 1 / n
    return out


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
    t, nums = parse(text)
    if not 1 <= len(nums) <= 7:
        return program10.predict(text)
    m = load()
    sim = 0
    for prefix, bag, weight in [
        ("a", features(t, m["vocab"]), 0.55),
        ("b", cues(t), 0.45),
    ]:
        x = np.zeros_like(m[prefix + "idf"])
        for k, v in bag.items():
            x[k] = v**0.5
        x *= m[prefix + "idf"]
        x /= max(np.linalg.norm(x), 1e-8)
        sim += weight * np.add.reduceat(
            x[m[prefix + "idx"]] * m[prefix + "values"], m[prefix + "starts"]
        )
    sim *= np.where(m["sizes"] == len(nums), 1, 0.25)
    score = (sim + sim**2) @ m["coeff"]
    votes = Counter()
    sol = {}
    for i in np.argsort(-score):
        if score[i] <= 0:
            break
        try:
            v, e = execute(m["codes"][i], nums)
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
