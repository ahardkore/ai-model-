"""Chat integration for the optional paragraph index."""

import re, sqlite3
from contextlib import closing
import hybrid92, rank93, book81, mobile20, semantic41, choice79


def indexed(path, session, book=None):
    with closing(sqlite3.connect(path)) as db:
        return bool(
            db.execute("SELECT 1 FROM sqlite_master WHERE name='dense92'").fetchone()
            and db.execute(
                "SELECT 1 FROM dense92 d JOIN books b ON b.id=d.book WHERE b.session=? AND (? IS NULL OR b.id=?) LIMIT 1",
                (session, book, book),
            ).fetchone()
        )


def build(path, session):
    try:
        semantic41.load()
        n = hybrid92.build(path, session)
    except (FileNotFoundError, ImportError):
        return "Install MiniLM and its vocabulary per releases/v0.93/README.md."
    if not indexed(path, session):
        return "Import a book first."
    return f"Hybrid search active · {n} new paragraphs indexed. Ask a question or use /readbooks."


def answer(path, session, text, automatic=False, *, rerank=True):
    q = text.strip()
    book = None
    if automatic:
        if not re.match(r"^(?:what|where|when|which|how|who|why)\s", q, re.I):
            return
    elif m := re.fullmatch(r"(\d+)\s+(.+)", q):
        book = int(m[1])
        q = m[2]
    if not q or not indexed(path, session, book):
        return
    try:
        rows = rank93.ranked(path, session, q, book)
        if not rows:
            return
        if automatic and not set(choice79.terms(q)).intersection(
            choice79.terms(rows[0][-1])
        ):
            return
        net = mobile20.load()
        if rerank:
            import spans94

            hit = spans94.choose(*spans94.candidates(net, q, rows))
        else:
            hit = book81.read(net, q, rows)
    except (FileNotFoundError, ImportError):
        return
    if not hit:
        return
    v, quote, (name, num, seq, label, _) = hit
    return f"{v} [{name} · book {num} · {label} #{seq}] “{quote}”"
