"""Post-generation evidence search. Never relabel later evidence as prompt context."""

import re
import verify99, library47, evidence97, expand99


def related(q, answer, rows):
    tokens = verify99.words(answer)
    keys = set(verify99.words(q)) - verify99.STOP
    if not tokens or len(tokens) > 16 or not keys:
        return
    pattern = re.compile(
        r"(?<!\w)" + r"\W+".join(map(re.escape, tokens)) + r"(?!\w)", re.I
    )
    best = None
    for title, body, source in rows:
        for match in pattern.finditer(body):
            excerpt = body[max(0, match.start() - 145) : match.end() + 145].strip()
            common = keys.intersection(verify99.words(excerpt))
            if not common:
                continue
            score = verify99.estimate(q, answer, excerpt)
            if score is None:
                continue
            candidate = (score, len(common), title, source, excerpt)
            if best is None or candidate[:2] > best[:2]:
                best = candidate
    return best


def report(q, answer, excerpt):
    check = verify99.describe(q, answer, excerpt)
    if verify99.features(q, answer, excerpt) is not None:
        return check
    rows = expand99.candidates(q, evidence97.shortlist(q)) + library47.lookup(q)[:4]
    hit = related(q, answer, rows)
    if not hit:
        return check
    score, _, title, source, quote = hit
    return (
        check
        + f"\n\nRelated mention found after answering: {title} · {source}\n“{quote}”\nQuestion–span match {score:.2f}/1 (not proof)."
    )
