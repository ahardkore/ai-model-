"""Predict common operation sequences, then retrieve a demonstration per sequence."""

import re, numpy as np
from functools import lru_cache
import arithmetic38 as base
from choice09 import ROOT, words

MODEL = ROOT / "Grove-Structure-v0.39.npz"


def pattern(code):
    return "".join(re.findall(r"[+*/-]", code))


def features(q):
    tokens = re.findall(r"\d+(?:[.,]\d+)*|[a-z]+|[$%]", q.lower())[:256]
    nums = []
    for i, t in enumerate(tokens):
        if (
            t[0].isdigit()
            or t in "two three four five six seven eight nine ten".split()
        ):
            nums.append(i)
            tokens[i] = "#"
    keys = ["count:" + str(len(nums))] * 3 + ["length:" + str(len(tokens) // 15)]
    keys += tokens + [" ".join(p) for p in zip(tokens, tokens[1:], strict=False)]
    for j, i in enumerate(nums):
        for d in (-2, -1, 1, 2):
            if 0 <= i + d < len(tokens):
                keys.append(f"{j}:{d}:{tokens[i+d]}")
    keys += ["end:" + w for w in tokens[-8:]]
    return keys


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return (
            {k: i for i, k in enumerate(f["keys"].tolist())},
            f["weights"],
            f["bias"],
            f["labels"].tolist(),
        )


def select(q):
    vocab, w, b, labels = load()
    ids = [vocab[k] for k in features(q) if k in vocab]
    scores = b + w[ids].sum(0) / max(1, len(ids)) ** 0.5
    keys = set(base.terms(q))
    seen = words(q)
    out = []
    for i in np.argsort(-scores)[:5]:
        pool = [
            (text, code) for text, code in groups()[labels[i]] if words(text) != seen
        ]
        if pool:

            def similarity(row):
                other = set(base.terms(row[0]))
                return len(keys & other) / max(1, len(keys | other))

            out.append(max(pool, key=similarity))
        if len(out) == 3:
            break
    return out


@lru_cache(1)
def groups():
    from collections import defaultdict

    rows = defaultdict(list)
    for text, code in base.index().execute("select question,program from examples"):
        rows[pattern(code)].append((text, code))
    return rows


def respond(engine, q):
    return base.respond(engine, q, select)
