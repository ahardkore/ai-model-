"""Answer first; compare a source-bound phrase with the options only afterwards."""

import re
import choice83, spans94, rank93, mobile20


def key(text):
    return re.sub(
        r"^(?:a|an|the) ",
        "",
        " ".join(text.casefold().strip().rstrip(".,;:!?").split()),
    )


def resolve(hit, options, baseline):
    if not hit:
        return baseline
    v, quote, row = hit
    matches = [i for i, a in enumerate(options) if key(a) == key(v)]
    if not key(v) or len(matches) != 1:
        return baseline
    return matches[0], row, row[-1]


def pair(path, session, q, options):
    rows = rank93.ranked(path, session, q)
    hit = spans94.choose(*spans94.candidates(mobile20.load(), q, rows))
    old = choice83.select(path, session, q, options)
    return old, resolve(hit, options, old)
