"""Learned extractive support estimate, never a claim of independent truth."""

import re
from functools import lru_cache
from pathlib import Path
import numpy as np
import select65

MODEL = Path(__file__).with_name("models") / "Grove-Verify-v0.99.npz"
STOP = set(
    "a an the in at to on from and of was were is are by for did do does has had have with it that as this or what when where why who which how whose whom".split()
)


def words(s):
    return re.findall(r"\w+", s.casefold())


def windows(q, a, body):
    query = words(q)
    answer = words(a)
    tokens = words(body)
    if not query or not answer or len(answer) > 64:
        return
    keys = set(query) - STOP
    aset = set(answer)
    pairs = set(zip(query, query[1:], strict=False))
    n = len(answer)
    for i, w in enumerate(tokens):
        if w != answer[0] or tokens[i : i + n] != answer:
            continue
        end = i + n
        x = [
            len(query),
            n,
            len(keys),
            len(tokens),
            i / len(tokens),
            len(keys & aset),
            int(bool(re.search("[0-9]", a))),
            int(a[:1].isupper()),
            int(any(t in answer for t in ["in", "of", "to"])),
        ]
        x.extend(
            int(t in query[:3])
            for t in "who how when where which many much year what why".split()
        )
        for size in (3, 8, 20, 45):
            before = tokens[max(0, i - size) : i]
            after = tokens[end : end + size]
            ctx = before + after
            x.extend(
                [
                    len(keys.intersection(before)),
                    len(keys.intersection(after)),
                    len(keys.intersection(ctx)) / max(1, len(keys)),
                    len(pairs.intersection(zip(ctx, ctx[1:], strict=False))),
                    sum(t in keys for t in ctx),
                ]
            )
        x.extend(
            [
                int(i > 0 and tokens[i - 1] == t)
                for t in ["in", "by", "of", "the", "a", "to", "from", "was", "is", "on"]
            ]
        )
        x.extend(
            [
                int(end < len(tokens) and tokens[end] == t)
                for t in ["was", "is", "are", "of", "and"]
            ]
        )
        yield x


def features(q, a, body):
    return max(
        windows(q, a, body), key=lambda row: row[26] + row[31] + row[36], default=None
    )


@lru_cache(None)
def model():
    with np.load(MODEL, allow_pickle=False) as file:
        return dict(file)


def estimate(q, a, body):
    x = features(q, a, body)
    if x is None:
        return None
    logit = select65.predict(np.asarray([x]), model())[0]
    return float(1 / (1 + np.exp(-logit)))


def describe(q, a, body):
    score = estimate(q, a, body)
    if score is None:
        return "Evidence check: no matching answer span (not a contradiction)."
    return f"Evidence check: question–span match {score:.2f}/1 (experimental, not truth probability)."
