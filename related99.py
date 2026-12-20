"""Propose a single related training example using MiniLM and the v65 selector."""

import numpy as np
import rank13, semantic41, select65
from train06 import normalize


def lookup(db, q):
    rows = [
        r for r in rank13.candidates(db, q) if normalize(r["subject"]) != normalize(q)
    ]
    if not rows:
        return None
    v = semantic41.embed([q] + [r["subject"] for r in rows])
    similarity = v[1:] @ v[0]
    order = np.argsort(-similarity)[:16]
    short = [rows[i] for i in order]
    x = select65.features(q, short, similarity[order])
    scores = select65.predict(x)
    i = int(scores.argmax())
    r = short[i]
    return r["subject"], r["value"], float(scores[i])


def augment(messages, example):
    if not example:
        return messages
    q, a, _ = example
    return (
        messages[:-1]
        + [
            dict(role="user", content=q.rstrip("?") + "?"),
            dict(role="assistant", content=a),
        ]
        + messages[-1:]
    )
