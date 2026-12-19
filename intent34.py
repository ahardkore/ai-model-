import numpy as np
from functools import lru_cache
import intent27 as base

MODEL = base.MODEL.with_name("Grove-Subword-v0.34.npz")


def grams(q):
    text = " " + " ".join(base.words(q)[:80]) + " "
    return sorted(
        {text[i : i + n] for n in (3, 4, 5) for i in range(len(text) - n + 1)}
    )


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return (
            dict(zip(f["keys"].tolist(), range(len(f["keys"])))),
            f["weights"],
            float(f["scale"]),
        )


def extra(q, vocab, w):
    ids = [vocab[k] for k in grams(q) if k in vocab]
    return w[ids].sum(0) / max(1, len(ids)) ** 0.5


def predict(q):
    vocab, w, scale = load()
    return str(
        base.load()["labels"][(base.logits(q) + scale * extra(q, vocab, w)).argmax()]
    )


def respond(q):
    if not base.words(q):
        return "Enter a request to classify."
    return (
        "Closest intent: "
        + predict(q).replace("_", " ")
        + " · classification only, no action taken."
    )
