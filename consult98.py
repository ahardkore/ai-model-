"""Local reference lookup with passage-specific relevance and provenance."""

import evidence97, book81, mobile20, cross74


def lookup(q):
    rows = evidence97.shortlist(q)
    if not rows:
        return None
    texts = [f"{t}: {b}" for t, b, _ in rows]
    scores = cross74.scores(q, texts)
    ranked = [(*rows[i], texts[i]) for i in scores.argsort()[::-1]]
    hit = book81.read(mobile20.load(), q, ranked)
    if not hit:
        return None
    value, quote, row = hit
    score = float(scores[texts.index(row[-1])])
    title, body, source, _ = row
    if source.startswith("WordNet") and value == title:
        value = value.split(", ")[0]
    return value, quote, title, source, score


def pick(hit):
    return hit is not None and hit[-1] >= 5
