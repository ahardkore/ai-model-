"""Lightweight semantic ranker. Only NumPy and local int8 vectors at inference."""

from functools import lru_cache
from pathlib import Path
import re
import numpy as np

ROOT = Path(__file__).resolve().parent / "models"
VECTORS = ROOT / "Grove-Potion-v0.9.npz"
MODEL = ROOT / "Grove-Choice-v0.9.npz"
STOP = set(
    "a an the of this in on or and is at it from as to are be would for what which how that with was were do does has have by will if you".split()
)


@lru_cache(maxsize=1)
def table():
    with np.load(VECTORS, allow_pickle=False) as f:
        return {w: i for i, w in enumerate(f["words"].tolist())}, f["matrix"], f["scale"]


@lru_cache(maxsize=12000)
def vector(word):
    vocab, matrix, scale = table()
    pieces = []
    pos = 0
    if len(word) > 64:
        return np.zeros(256, "f")
    while pos < len(word):
        for end in range(len(word), pos, -1):
            key = ("##" if pos else "") + word[pos:end]
            if key in vocab:
                i = vocab[key]
                pieces.append(matrix[i] * scale[i])
                pos = end
                break
        else:
            break
    if not pieces:
        return np.zeros(256, "f")
    return sum(pieces) / len(pieces)


def words(text):
    return re.findall(r"\w+", text.casefold())


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def encode(tokens):
    raw = np.stack([vector(w) for w in tokens] or [np.zeros(256, "f")])
    return unit(raw.sum(0)), unit(raw)


def features(question, answers):
    q = words(question)[:160]
    content = [w for w in q if w not in STOP] or q
    qv, qm = encode(content)
    full, _ = encode(q)
    neg = float(bool(set(q) & {"except", "not", "least", "unlikely", "false", "incorrect"}))
    options = [words(a)[:100] for a in answers]
    shared = set.intersection(*map(set, options))
    rows = []
    vecs = []
    for a, t in zip(answers, options, strict=False):
        unique = [w for w in t if w not in shared and w not in STOP] or t
        av, am = encode(unique)
        af, _ = encode(t)
        vecs.append(av)
        match = qm @ am.T
        overlap = set(unique) & set(content)
        top = match.max(axis=1)
        rows.append(
            [
                qv @ av,
                full @ af,
                qv @ af,
                full @ av,
                match.max(),
                match.mean(),
                top.mean(),
                match.max(0).mean(),
                top[-1],
                (qm @ av).max(),
                (am @ qv).max(),
                len(overlap),
                len(overlap) / max(1, len(unique)),
                np.log1p(len(a)),
                len(t),
                len(set(t)),
                float(a[0].isupper()),
                float(bool(re.search(r"\d", a))),
                float("all" in t),
                float("none" in t),
                np.mean([np.linalg.norm(vector(w)) for w in unique] or [0]),
                len(content),
                neg,
            ]
        )
    sims = np.stack(vecs) @ np.stack(vecs).T
    np.fill_diagonal(sims, -1)
    raw = np.column_stack([rows, sims.max(1), sims.mean(1), sims.std(1)])
    delta = raw - raw.mean(0)
    return np.column_stack([raw, delta, delta / (raw.std(0) + 0.001), neg * delta[:, :11]]).astype(
        "f"
    )


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def scores(x):
    w = weights()
    z = np.clip((x - w["mean"]) / w["std"], -6, 6)
    return np.tanh(z @ w["hidden"] + w["bias"]) @ w["out"]


def respond(text):
    q, *a = map(str.strip, text.split("|"))
    if not q or not 2 <= len(a) <= 8 or not all(a):
        return "Use /choose question | option A | option B (up to 8 options)"
    i = int(scores(features(q, a)).argmax())
    return f"Experimental choice {i+1}: {a[i]}"
