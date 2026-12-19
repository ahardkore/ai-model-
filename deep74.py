"""Search book chunks and compare relevant paragraphs with a local cross-encoder."""

import re, numpy as np
import rank42, cross74, answer43


def shortlist(q, rows):
    parts = []
    for row in rows:
        body = row[-1]
        paragraphs = [s.strip() for s in re.split(r"\n\s*\n", body) if s.strip()]
        if not paragraphs or len(paragraphs) > 6 or len(body) < 500:
            paragraphs = [body]
        parts.extend((row, p) for p in paragraphs)
    if not parts:
        return []
    if rank42.evidence16.terms(q):
        base = rank42.features(q, parts) @ rank42.load()
    else:
        base = np.zeros(len(parts))
    ids = np.argsort(-base, kind="stable")[:6]
    logits = cross74.scores(q, [parts[i][1] for i in ids])
    combined = logits + 0.4 * base[ids]
    return [(combined[k], *parts[ids[k]]) for k in np.argsort(-combined, kind="stable")]


def choose(q, ranked, net):
    best = None
    for prior, row, body in ranked[:2]:
        score, value, quote = net.scored(body, q)
        score += prior
        if value and value in quote and (best is None or score > best[0]):
            refined = answer43.refine(q, value, quote)
            best = score, refined if refined and refined in quote else value, quote, row
    return best[1:] if best else None
