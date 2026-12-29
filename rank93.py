"""Learned paragraph scoring; no question IDs or answer options as features."""

from functools import lru_cache
from pathlib import Path
from collections import Counter
import numpy as np
import choice79, select65, hybrid92, paragraph83

MODEL = Path(__file__).parent / "models/Grove-Rank-v0.93.npz"


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as z:
        return dict(z)


def features(q, lex, dense):
    ranks = {row: i for i, row in enumerate(lex)}
    sim = {row: (i, s) for i, (row, s) in enumerate(dense)}
    rows = list(dict.fromkeys([*lex, *sim]))
    query = choice79.terms(q)
    terms = set(query)
    pairs = choice79.grams(query)
    corpus = [choice79.terms(r[-1]) for r in rows]
    freq = Counter(t for doc in corpus for t in set(doc))
    x = []
    for row, doc in zip(rows, corpus, strict=False):
        j, s = sim.get(row, (25, 0))
        i = ranks.get(row, 25)
        common = set(doc) & terms
        f = [
            i,
            j,
            s,
            len(doc),
            len(query),
            len(common),
            len(common) / max(1, len(terms)),
            len(pairs & choice79.grams(doc)),
            sum(1 / freq[t] for t in common),
            len(terms - common),
            len(set(doc) - terms),
        ]
        for width in (8, 20, 40):
            f.append(
                max(
                    (
                        len(terms.intersection(doc[k : k + width]))
                        for k in range(0, len(doc), width // 2)
                    ),
                    default=0,
                )
            )
        x.append(f)
    a = np.array(x, dtype="f")
    return rows, np.column_stack((a, a - a.max(0)))


def ranked(path, session, q, book=None):
    lex = paragraph83.candidates(path, session, q, book)
    dense = hybrid92.dense(path, session, q, book)
    if not dense:
        return lex
    rows, x = features(q, lex, dense)
    scores = select65.predict(x, load())
    return [rows[i] for i in np.argsort(-scores, kind="stable")]
