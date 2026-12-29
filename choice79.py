"""Choose among options using evidence from an imported session library."""

import re
import books, choice10
from extract06 import stem
from choice09 import words


def terms(text):
    return [stem(w) for w in words(text) if w not in choice10.STOP]


def grams(ts):
    return set(zip(ts, ts[1:], strict=False))


def select(path, session, q, options):
    rows = books.candidates(path, session, q, expanded=True)
    query = terms(q)
    query_set = set(query)
    bigrams = grams(query)
    opts = [terms(a) for a in options]
    shared = set.intersection(*(set(a) for a in opts))
    best = [(0, None, None) for _ in options]
    for rank, row in enumerate(rows):
        for body in re.split(r"\n\s*\n", row[-1]):
            t = terms(body)
            seen = set(t)
            pairs = grams(t)
            if not seen:
                continue
            coverage = len(query_set & seen) / max(1, len(query_set))
            strength = (
                coverage
                + 0.45 * len(bigrams & pairs) / max(1, len(bigrams))
                + 0.12 / (1 + rank)
            )
            for i, a in enumerate(opts):
                focus = set(a) - shared - query_set
                if not focus or not focus & seen:
                    continue
                match = len(focus & seen) / len(focus)
                overlap = len(grams(a) & pairs) / max(1, len(a) - 1)
                score = strength * (match + 0.25 * overlap)
                if score > best[i][0]:
                    best[i] = score, row, body.strip()
    order = sorted(range(len(options)), key=lambda i: -best[i][0])
    first, second = order[:2]
    if best[first][0] < 0.3 or best[first][0] == best[second][0]:
        return choice10.predict(q, options), None, None
    return first, *best[first][1:]


def respond(path, session, text):
    q, *options = map(str.strip, text.split("|"))
    if not q or not 2 <= len(options) <= 8 or not all(options):
        return "Use /bookchoice question | option A | option B (up to 8 options)"
    i, row, quote = select(path, session, q, options)
    answer = f"Suggested choice {i+1}: {options[i]}"
    if row is None:
        return answer + "\nCompact prediction only; no clear library match."
    name, num, seq, label, _ = row
    return f"{answer}\nRelated text [{name} · book {num} · {label} #{seq}]\n“{quote}”"
