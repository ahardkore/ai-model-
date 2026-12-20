"""Question-conditioned context for the local ChatML generator."""

import re
import expand99
import evidence97, cross74, sources98


def retrieve(q, limit=360):
    if len(q) > 220 or not re.fullmatch(
        r"(?:what|which|who|where|when|how) .+\?", q, re.I
    ):
        return
    rows = expand99.candidates(q, evidence97.shortlist(q))
    if not rows:
        return
    try:
        scores = cross74.scores(q, [f"{t}: {b}" for t, b, _ in rows])
    except (FileNotFoundError, ImportError):
        return
    i = int(scores.argmax())
    if scores[i] < 3:
        return
    t, b, s = rows[i]
    return t, s, sources98.excerpt(q, b, limit)


def augment(prompt, hit):
    title, source, quote = hit
    content = (
        f"Reference (may not be relevant): {title}: {quote}\nQuestion: "
        + prompt[-1]["content"]
    )
    return prompt[:-1] + [dict(role="user", content=content)]
