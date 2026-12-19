"""Combine paragraph BM25 relevance with distinct option mentions."""

import paragraph81, choice79


def select(path, session, q, options):
    rows = paragraph81.candidates(path, session, q)
    return score(path, session, q, options, rows)


def score(path, session, q, options, rows):
    query = choice79.terms(q)
    query_set = set(query)
    opts = [choice79.terms(a) for a in options]
    shared = set.intersection(*(set(a) for a in opts))
    best = [(0, None, None) for _ in options]
    for rank, row in enumerate(rows):
        body = row[-1]
        t = choice79.terms(body)
        seen = set(t)
        pairs = choice79.grams(t)
        coverage = len(query_set & seen) / max(1, len(query_set))
        strength = (0.2 + 0.8 * coverage) / (1 + rank) ** 0.37
        for i, a in enumerate(opts):
            focus = set(a) - shared - query_set
            if not focus or not focus & seen:
                continue
            match = len(focus & seen) / len(focus)
            overlap = len(choice79.grams(a) & pairs) / max(1, len(a) - 1)
            score = strength * (match + 0.25 * overlap)
            if score > best[i][0]:
                best[i] = score, row, body
    first, second = sorted(range(len(options)), key=lambda i: -best[i][0])[:2]
    if best[first][0] < 0.18 or best[first][0] == best[second][0]:
        return choice79.select(path, session, q, options)
    return first, *best[first][1:]
