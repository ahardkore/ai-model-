"""Compare short answer spans from separate local passages, retaining provenance."""

import math
from functools import lru_cache
import sqlite3
import manuals21, mobile20, rank17, evidence16


@lru_cache(1)
def manual_index():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute(
        "create virtual table sections using fts5(body,manual unindexed,tokenize='porter unicode61')"
    )
    db.executemany(
        "insert into sections(rowid,body,manual) values(?,?,?)",
        manuals21.index().execute("select rowid,body,manual from passages"),
    )
    db.commit()
    return db


def manual(q, limit=4):
    terms = evidence16.terms(q)
    if not terms:
        return []
    query = " OR ".join('"' + t + '"' for t in terms)
    return [
        (f"{name} · excerpt {i}", body)
        for i, body, name in manual_index().execute(
            "select rowid,body,manual from sections where sections match ? order by rank limit ?",
            (query, limit),
        )
    ]


def wiki(q, path=evidence16.INDEX):
    return [
        (f"{source} · {title}", body)
        for _, _, title, body, source in rank17.ranked(q, path)[:4]
    ]


def evaluate(net, q, rows):
    candidates = []
    for i, (ref, body) in enumerate(rows):
        score, value, quote = net.scored(body, q)
        if value and value in quote:
            candidates.append((score - 2 * math.log1p(i), value, quote, ref, i))
    return candidates


def best(candidates):
    return max(candidates, key=lambda row: row[0], default=None)


def respond(q, army=False, retrieve_manual=manual):
    rows = retrieve_manual(q)[:4] if army else wiki(q)
    if not rows:
        return (
            "No matching passages."
            if army or evidence16.INDEX.exists()
            else "Run python build16.py first."
        )
    try:
        net = mobile20.load()
    except (FileNotFoundError, ImportError):
        return (
            "Install the optional MobileBERT reader following releases/v0.20/README.md."
        )
    hit = best(evaluate(net, q, rows))
    if not hit:
        return "No answer found."
    _, answer, quote, source, _ = hit
    return f"Suggested answer: {answer}\n{source}\n“{quote}”"
