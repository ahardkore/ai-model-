"""Learn an answer selection policy from packed reader predictions and evidence features."""

from pathlib import Path
from functools import lru_cache
import re
import numpy as np
import choice79, verify99, mobile20, spans94, select65

MODEL = Path(__file__).with_name("models") / "Grove-Adapt-v0.99.npz"


@lru_cache(None)
def load():
    with np.load(MODEL, allow_pickle=False) as z:
        return dict(z)


def candidates(q, rows):
    original, hits, x = spans94.candidates(mobile20.load(), q, rows)
    if not hits:
        return original, [], None
    query = set(choice79.terms(q))
    extra = []
    for i, (v, quote, row) in enumerate(hits):
        features = verify99.features(q, v, row[-1])
        score = verify99.estimate(q, v, row[-1]) if features else None
        terms = set(choice79.terms(row[-1]))
        key = v.casefold()
        extra.append(
            [
                i,
                score if score is not None else -1,
                len(query & terms) / max(1, len(query)),
                len(query & set(choice79.terms(row[0]))),
                bool(re.match(r"^(?:the|an?) ", key)),
                bool(re.search(r"\d", v)),
                bool(re.search(r"\b\d{4}\b", v)),
                len(v.split()) > 5,
                v == original[0] if original else False,
                *[
                    int(q.casefold().startswith(t))
                    for t in (
                        "when",
                        "where",
                        "who",
                        "what year",
                        "how many",
                        "how much",
                        "why",
                    )
                ],
            ]
        )
    return original, hits, np.column_stack([x, extra])


def select(bundle):
    original, hits, x = bundle
    if not hits:
        return original
    scores = select65.predict(x, load())
    return hits[int(scores.argmax())]
