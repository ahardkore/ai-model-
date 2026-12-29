"""Closed-set request labeling. A prediction is not an executed command."""

from functools import lru_cache
import numpy as np
from choice09 import ROOT, words, encode, STOP

MODEL = ROOT / "Grove-Intent-v0.27.npz"
UTILITY = "calculator date definition flip_coin measurement_conversion roll_dice spelling time timer translate weather tell_joke".split()


def features(q):
    tokens = words(q)[:80]
    content = [t for t in tokens if t not in STOP] or tokens
    v, _ = encode(content)
    u, _ = encode(tokens)
    keys = tokens + [a + " " + b for a, b in zip(tokens, tokens[1:], strict=False)]
    return np.concatenate([v, u]), keys


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        w = dict(f)
    w["lookup"] = {s: i for i, s in enumerate(w.pop("keys").tolist())}
    return w


def logits(q):
    w = load()
    v, keys = features(q)
    ids = [w["lookup"][k] for k in keys if k in w["lookup"]]
    scores = v @ w["dense"] + w["bias"]
    if ids:
        scores += w["sparse"][ids].sum(0) / np.sqrt(len(ids))
    return scores


def predict(q, utility=False):
    scores = logits(q)
    labels = load()["labels"]
    allowed = np.isin(labels, UTILITY) if utility else np.ones(len(labels), bool)
    return str(labels[np.where(allowed, scores, -np.inf).argmax()])


def respond(q, utility=False):
    if not words(q):
        return "Enter a request to classify."
    return (
        "Closest intent: "
        + predict(q, utility).replace("_", " ")
        + " · classification only, no action taken."
    )
