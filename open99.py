"""Last-resort Local tools passage extraction; never override a chat model."""

import re
import evidence97, cross74, mobile20


def answer(q):
    if (
        not evidence97.INDEX.is_file()
        or len(q) > 240
        or not re.match(r"^(who|which|what|where|when|how) .+\?$", q, re.I)
    ):
        return
    rows = evidence97.shortlist(q)
    if not rows:
        return
    texts = [f"{title}: {body}" for title, body, source in rows]
    try:
        scores = cross74.scores(q, texts)
        idx = int(scores.argmax())
        if scores[idx] < 5:
            return
        score, span, quote = mobile20.load().scored(texts[idx], q)
    except (ImportError, FileNotFoundError):
        return
    if score < 3 or not span.strip() or span not in quote or "\n" in span:
        return
    title, body, source = rows[idx]
    if not body.strip():
        return
    second, value, excerpt = mobile20.load().scored(body, q)
    if second < 8 or value.casefold() != span.casefold() or value not in excerpt:
        return
    span, quote = value, excerpt
    return f"{span}\nPossible answer from {title} · {source}\n“{quote}”"
