"""Local question answering from imported paragraphs or offline reference text."""

import re
import adapt99, paragraph83, cross74, expand99, evidence97, library47


def collect(path, session, q):
    books = paragraph83.candidates(path, session, q)
    if books:
        return [
            (name, f"book {num} · {label} #{seq}", body)
            for name, num, seq, label, body in books[:12]
        ]
    refs = expand99.candidates(q, evidence97.shortlist(q)) + library47.lookup(q)[:4]
    return list(dict.fromkeys((t, s, b) for t, b, s in refs if b.strip()))


def rank(q, rows):
    if len(rows) < 2:
        return rows
    try:
        scores = cross74.scores(q, [r[-1] for r in rows])
    except (FileNotFoundError, ImportError):
        return rows[:6]
    return [rows[i] for i in scores.argsort()[::-1][:6]]


def answer(path, session, q):
    if (
        len(q) > 400
        or q.startswith("/")
        or not (
            q.endswith("?")
            or re.match(r"^(?:what|how|where|which|who|when|why) ", q, re.I)
        )
    ):
        return
    rows = collect(path, session, q)
    if not rows:
        return
    try:
        hit = adapt99.select(adapt99.candidates(q, rank(q, rows)))
    except (FileNotFoundError, ImportError):
        return
    if hit:
        value, quote, (name, source, body) = hit
        if value in quote and quote in body:
            return f"{value}\nSuggested extract · {name} · {source}\n“{quote}”"
