"""Rank paragraph spans while preserving their original book and chunk IDs."""

import re
import numpy as np
import rank42, answer43, mobile20


def choose(question, rows, *, compact=False):
    if not rows:
        return None
    net = None
    if not compact:
        try:
            net = mobile20.load()
        except (FileNotFoundError, ImportError):
            pass
    parts = []
    for row in rows:
        body = row[-1]
        paragraphs = [s.strip() for s in re.split(r"\n\s*\n", body) if s.strip()]
        if not paragraphs or len(paragraphs) > 6 or len(body) < 500:
            paragraphs = [body]
        parts.extend((row, p) for p in paragraphs)
    if rank42.evidence16.terms(question):
        scores = rank42.features(question, parts) @ rank42.load()
    else:
        scores = np.zeros(len(parts))
    order = np.argsort(-scores, kind="stable")
    if net is None:
        import extract19

        row, body = parts[order[0]]
        value, quote = extract19.select(body, question)
        return value, quote, row
    best = None
    for rank, i in enumerate(order[:2]):
        row, body = parts[i]
        score, value, quote = net.scored(body, question)
        score += scores[i] - 2 * np.log1p(rank)
        if value and value in quote and (best is None or score > best[0]):
            refined = answer43.refine(question, value, quote)
            if refined and refined in quote:
                value = refined
            best = score, value, quote, row
    return best[1:] if best else None
