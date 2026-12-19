"""Session-local semantic recall over durable project rows. No duplicate storage."""

import numpy as np
from choice09 import encode, words, STOP
import workspace


def compact(text):
    tokens = words(text)[:100]
    return encode([w for w in tokens if w not in STOP] or tokens)[0]


def lexical(q, text):
    a = set(words(q)) - STOP
    b = set(words(text)) - STOP
    return len(a & b) / max(1, len(a | b))


def shortlist(q, texts, matrix):
    score = matrix @ compact(q) + 0.35 * np.array([lexical(q, t) for t in texts])
    return np.argsort(-score, kind="stable")[:24]


def rerank(q, texts, ids, vectors):
    score = vectors[1:] @ vectors[0] + 0.15 * np.array(
        [lexical(q, texts[i]) for i in ids]
    )
    return ids[np.argsort(-score, kind="stable")]


def search(path, session, q, *, conversational=False):
    with workspace.connect(path) as db:
        rows = []
        for table, cols in [
            ("facts", "question,answer"),
            ("preferences", "title,body"),
            ("notes", "title,body"),
            ("turns", "question,answer"),
        ]:
            for title, body in db.execute(
                f"SELECT {cols} FROM {table} WHERE session=? ORDER BY rowid DESC",
                (session,),
            ):
                if table == "turns" and title.startswith("/"):
                    continue
                rows.append((table, title, body))
    if not rows or not words(q):
        return []
    texts = [
        t if kind in ("turns", "facts") else t + " " + body[:450]
        for kind, t, body in rows
    ]
    ids = shortlist(q, texts, np.stack([compact(t) for t in texts]))
    try:
        import semantic41

        v = semantic41.embed([q] + [texts[i] for i in ids])
        ranked = rerank(q, texts, ids, v)
        similarity = v[1 + list(ids).index(ranked[0])] @ v[0]
        ids = ranked
    except (ImportError, FileNotFoundError):
        similarity = compact(q) @ compact(texts[ids[0]])
    if conversational:
        best = ids[0]
        return [rows[best]] if matches(q, texts[best], similarity) else []
    return [rows[i] for i in ids[:3]]


def respond(path, session, q):
    rows = search(path, session, q)
    if not rows:
        return "No saved context for this session."
    return "Related session records:\n" + "\n\n".join(
        f"[{kind}] {title[:180]} → {body[:400]}" for kind, title, body in rows
    )


def matches(q, text, similarity):
    terms = set(words(q)) - STOP
    return bool(terms) and (terms <= set(words(text)) or similarity >= 0.68)


def conversation(path, session, topic):
    rows = search(path, session, topic, conversational=True)
    if not rows:
        return "I couldn’t find a close match in this session."
    kind, title, body = rows[0]
    return f"Closest session record [{kind}]: {title[:180]}\n{body[:600]}"
