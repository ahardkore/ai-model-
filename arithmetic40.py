"""Learn positional programs from training demonstrations."""

import re, numpy as np
from fractions import Fraction
from functools import lru_cache
import arithmetic39 as prior, arithmetic37, program10
from word07 import SMALL

MODEL = prior.ROOT / "Grove-Bind-v0.40.npz"


def quantities(q):
    q = re.sub(r"(?<=\d),(?=\d{3}\b)", "", q.lower())
    return [
        str(SMALL.get(t, t))
        for t in re.findall(r"\d+(?:\.\d+)?|[a-z]+", q)
        if t[0].isdigit()
        or t in SMALL
        and t not in ("one", "half", "twice", "double", "dozen")
    ]


def template(q, code):
    nums = quantities(q)
    if not 2 <= len(nums) <= 8:
        return None
    lookup = {Fraction(x): str(i) for i, x in enumerate(nums)}
    if len(lookup) != len(nums):
        return None
    used = set()
    unknown = set()

    def bind(m):
        v = Fraction(m[0])
        i = lookup.get(v)
        if i is not None:
            used.add(i)
            return "x" + i
        if v not in (0, 1, 2, 3, 4, 5, 7, 10, 12, 24, 60, 100, 365, Fraction(1, 2)):
            unknown.add(v)
        return m[0]

    code = re.sub(r"(?<!\w)\d+(?:\.\d+)?", bind, code)
    if len(used) == len(nums) and not unknown:
        return code


def features(q):
    return prior.features(q) + ["n=" + str(len(quantities(q)))] * 5


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        labels = f["labels"].tolist()
        return (
            {k: i for i, k in enumerate(f["keys"].tolist())},
            f["weights"],
            f["bias"],
            labels,
            [len(set(re.findall(r"x\d+", s))) for s in labels],
        )


def transfer(q):
    nums = quantities(q)
    if not 2 <= len(nums) <= 8:
        return None
    vocab, w, b, labels, sizes = load()
    ids = [vocab[k] for k in features(q) if k in vocab]
    scores = b + w[ids].sum(0) / max(1, len(ids)) ** 0.5
    prefix = "".join(f"x{i} = {x}\n" for i, x in enumerate(nums))
    for i in np.argsort(-scores):
        if sizes[i] != len(nums):
            continue
        code = prefix + labels[i]
        try:
            value = arithmetic37.calculate(code)
        except (ArithmeticError, ValueError, SyntaxError):
            continue
        if value >= 0 and value.denominator == 1:
            return value, code
