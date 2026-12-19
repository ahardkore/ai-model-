"""Train-vocabulary transposition recovery for intent classification only."""

import json, re
from functools import lru_cache
from pathlib import Path
import intent27

DATA = Path(__file__).resolve().parent / "releases/v0.34/vocab.json"


@lru_cache(1)
def vocabulary():
    return json.loads(DATA.read_text())


def correct(q):
    vocab = vocabulary()

    def restore(match):
        w = match[0].lower()
        if w in vocab:
            return match[0]
        options = {w[:i] + w[i + 1] + w[i] + w[i + 2 :] for i in range(1, len(w) - 2)}
        candidates = [s for s in options if vocab.get(s, 0) >= 2]
        return candidates[0] if len(candidates) == 1 else match[0]

    return re.sub(r"\b[A-Za-z]{4,40}\b", restore, q)


def predict(q):
    return intent27.predict(correct(q))
