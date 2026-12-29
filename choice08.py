"""Tiny multiple-choice ranker for Raspberry Pi. Input order is not a feature."""

from functools import lru_cache
from pathlib import Path
import re
import zlib
import numpy as np

MODEL = Path(__file__).resolve().parent / "models/Grove-Choice-v0.8.npz"
WIDTH = 8192


def tokens(text):
    return re.findall(r"[\w']+", text.casefold())


def features(question, answers):
    q = set(tokens(question))
    choices = [tokens(x) for x in answers]
    common = set.intersection(*map(set, choices))
    longest = max(map(len, answers))
    inputs = []
    for s, a in zip(answers, choices, strict=False):
        overlap = q.intersection(a) - common
        row = [
            len(s) / longest,
            len(a) / 10,
            len(set(a)) / 10,
            len(overlap) / max(1, len(a)),
            float(bool(overlap)),
            float(bool(re.search(r"\d", s))),
            float(s[0].isupper()),
            float("all" in a or "none" in a),
        ]
        inputs.append(row)
    # Hashed question-answer interactions plus an answer-only prior.
    shared = sorted(q)[:32]
    ids = []
    for a in choices:
        keys = [(w, x) for x in sorted(set(a) - common)[:12] for w in [""] + shared]
        ids.append(
            np.array([zlib.crc32((w + "|" + x).encode()) % WIDTH for w, x in keys], dtype=np.int32)
        )
    return np.asarray(inputs, dtype="f"), ids


def forward(model, features):
    x, ids = features
    pool = np.stack([model["embedding"][i].sum(axis=0) / max(1, len(i)) ** 0.5 for i in ids])
    h = np.tanh(pool + x @ model["hidden"] + model["bias"])
    return h, h @ model["out"]


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return {k: f[k].astype("f") for k in f.files}


def predict(question, answers, model=None):
    _, scores = forward(weights() if model is None else model, features(question, answers))
    return int(scores.argmax())


def respond(text):
    question, *answers = [s.strip() for s in text.split("|")]
    if not question or not 2 <= len(answers) <= 8 or not all(answers):
        return "Use /choose question | option A | option B (up to 8 options)"
    i = predict(question, answers)
    return f"Experimental choice {i+1}: {answers[i]}"
