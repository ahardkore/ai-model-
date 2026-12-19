"""Compare spans from multiple paragraphs in one reader pass."""

import numpy as np
import paragraph81, mobile20, answer43


def read(net, q, rows):
    ids = net.tokenizer.encode(q, add_special_tokens=False).ids[:64]
    if not ids:
        return None
    context = []
    ranges = []
    for row in rows[:6]:
        doc = net.tokenizer.encode(row[-1], add_special_tokens=False)
        if not doc.ids:
            continue
        if len(ids) + len(context) + len(doc.ids) > 381:
            if context:
                continue
            _, v, quote = net.scored(row[-1], q)
            return (v, quote, row) if v and v in quote else None
        ranges.append((len(context), row, doc.offsets))
        context.extend(doc.ids)
        if 381 - len(ids) - len(context) < 20:
            break
    if not context:
        return None
    start, end = net.infer(ids, context)
    best = None
    for base, row, offsets in ranges:
        # Enumerate only spans contained in a single paragraph, including repeated values.
        n = len(offsets)
        for d in range(min(30, n)):
            scores = start[base : base + n - d] + end[base + d : base + n]
            i = int(np.argmax(scores))
            if best is None or scores[i] > best[0]:
                best = scores[i], row, offsets[i][0], offsets[i + d][1]
    _, row, a, b = best
    body = row[-1]
    v = body[a:b]
    quote = body[max(0, a - 100) : b + 100].strip()
    if not v or v not in quote:
        return None
    refined = answer43.refine(q, v, quote)
    return refined if refined and refined in quote else v, quote, row


def select(db, session, q, book=None):
    return read(mobile20.load(), q, paragraph81.candidates(db, session, q, book))


def respond(db, session, arg):
    num, _, q = arg.strip().partition(" ")
    if num.isdecimal() and q:
        book = int(num)
    else:
        book = None
        q = arg.strip()
    if not q:
        return "Use /readbooks [book number] question"
    try:
        hit = select(db, session, q, book)
    except (ImportError, FileNotFoundError):
        return "Install MobileBERT per releases/v0.20/README.md or use /findanswer."
    if not hit:
        return "No answer found in matching book text."
    v, quote, (name, num, seq, label, _) = hit
    return f"{v} [{name} · book {num} · {label} #{seq}] “{quote}”"
