"""Read competing paragraphs together, retaining source boundaries."""

import re
import books, book73, rank42, mobile20, answer43


def ranked(q, rows):
    parts = [
        (row, p.strip())
        for row in rows
        for p in re.split(r"\n\s*\n", row[-1])
        if p.strip()
    ]
    return rank42.rank(q, parts)


def read(net, q, parts):
    # Pack intact paragraphs in relevance order up to the reader's token budget.
    left = 381 - min(64, len(net.tokenizer.encode(q, add_special_tokens=False).ids))
    packed = []
    for row, p in parts[:6]:
        n = len(net.tokenizer.encode(p, add_special_tokens=False).ids)
        if packed and n > left:
            continue
        packed.append((row, p))
        left -= n
        if left < 20:
            break
    if not packed:
        return None
    body = "\n\n".join(p for _, p in packed)
    _, v, quote = net.scored(body, q)
    if not v or v not in quote:
        return None
    pos = body.index(quote) + quote.index(v)
    for row, p in packed:
        if 0 <= pos and pos + len(v) <= len(p):
            snippet = p[max(0, pos - 100) : pos + len(v) + 100].strip()
            refined = answer43.refine(q, v, snippet)
            return refined if refined and refined in snippet else v, snippet, row
        pos -= len(p) + 2
    return None


def select(db, session, q, book=None):
    try:
        net = mobile20.load()
    except (FileNotFoundError, ImportError):
        return book73.choose(q, books.candidates(db, session, q, book), compact=True)
    rows = books.candidates(db, session, q, book, expanded=True)
    return read(net, q, ranked(q, rows))
