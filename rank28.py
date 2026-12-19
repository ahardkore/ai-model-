"""Train-only question transfer with lexical and dense source positions."""

from functools import lru_cache
import numpy as np
import dense28, rank13, packs08

MODEL = rank13.MODEL.with_name("Grove-Rank-v0.28.npz")


def features(q, rows, lex, semantic):
    extra = []
    for group in (lex, semantic):
        pos = {r["ref"]: i for i, r in enumerate(group)}
        order = np.array([pos.get(r["ref"], 100) for r in rows])
        extra.extend([1 / (1 + order), np.log1p(order), order < 40])
    x = rank13.features(q, rows)
    w = rank13.load()
    prior = np.maximum(0, ((x - w["mu"]) / w["std"]) @ w["a"] + w["b"]) @ w["c"]
    return np.column_stack([x, prior, *extra]).astype("f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def rank(q, rows, lex, semantic):
    if not semantic or not rows:
        return rank13.rank(q, lex)
    w = load()
    x = (features(q, rows, lex, semantic) - w["mu"]) / w["std"]
    scores = np.maximum(0, x @ w["a"] + w["b"]) @ w["c"]
    return [rows[i] for i in np.argsort(-scores)[:3]]


def related(db, q):
    lex = rank13.candidates(db, q)
    semantic = dense28.dense(db, q)
    return rank(q, dense28.fuse(lex, semantic), lex, semantic)
