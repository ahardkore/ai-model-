"""Rerank transfer answers by local co-occurrence with question terms."""

import re, numpy as np
import library47, rank13, packs08, facts14, music15
from choice09 import words
from evidence16 import terms


def signals(q, rows, passages):
    w = rank13.load()
    x = (rank13.features(q, rows) - w["mu"]) / w["std"]
    scores = np.maximum(0, x @ w["a"] + w["b"]) @ w["c"]
    context = set(terms(q))
    docs = []
    for i, (title, body, source) in enumerate(passages):
        tokens = list(re.finditer(r"\w+", body))
        text = " " + " ".join(m[0].casefold() for m in tokens) + " "
        docs.append((i, title, body, source, tokens, text))
    support = []
    quotes = []
    for r in rows:
        value = words(r["value"])
        needle = " " + " ".join(value) + " "
        best = 0
        quote = None
        if len(needle) >= 5 and not set(value) <= set(words(q)):
            for i, title, body, source, tokens, text in docs:
                pos = text.find(needle)
                if pos < 0:
                    continue
                start = text.count(" ", 0, pos)
                end = start + len(value)
                a = tokens[max(0, start - 24)].start()
                b = tokens[min(len(tokens), end + 24) - 1].end()
                snippet = body[a:b]
                coverage = len(
                    context.intersection(words(title + " " + snippet))
                ) / max(1, len(context))
                strength = coverage * (0.75 + 0.25 / (i + 1))
                if strength > best:
                    best = strength
                    quote = (title, source, snippet)
        support.append(best)
        quotes.append(quote)
    return scores, np.array(support), quotes


def semantic_candidates(q, rows, combined):
    import semantic41

    ids = np.argsort(-combined)[:6]
    vectors = semantic41.embed([q] + [rows[k]["subject"] for k in ids])
    return ids, vectors[1:] @ vectors[0]


def respond(path, q, *, semantic=False):
    match = facts14.movie(q) or music15.lookup(q)
    if match:
        return f"{match[0]} — {match[1]}"
    with packs08.connect(path) as db:
        rows = rank13.candidates(db, q)
        if not rows:
            return "No matching evidence."
        scores, support, quotes = signals(q, rows, library47.lookup(q))
        combined = scores + 2 * support
        i = int(np.argmax(combined))
        if semantic:
            try:
                ids, sims = semantic_candidates(q, rows, combined)
            except (ImportError, FileNotFoundError):
                return "Install the optional MiniLM reader (v0.41) or use /fact48."
            i = ids[np.argmax(combined[ids] + 20 * sims)]
        row = rows[i]
        return format_answer(db, row, quotes[i])


def format_answer(db, row, quote):
    answer = f"Possible answer: {row['value']}\nRelated training question: {row['subject']} {packs08.cite(db,row)}"
    if quote:
        title, source, snippet = quote
        answer += f"\nRelated passage · {title} · {source}\n“{snippet}”"
    return answer
