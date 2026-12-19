"""Offline structured answers; fall back to explicitly attributed question transfer."""

import re, sqlite3
from contextlib import closing
from pathlib import Path
import rank13, packs08

INDEX = Path(__file__).resolve().parent / "films14.db"


def clean(text):
    return " ".join(
        re.findall(
            r"\w+",
            text.casefold().replace("'", "").replace("’", "").replace("&", " and "),
        )
    )


def title(text):
    return re.sub(r"^(?:the |a |an )?", "", clean(text))


def movie(q, path=INDEX):
    if not path.is_file():
        return None
    q = clean(q)
    role = None
    if m := re.fullmatch(
        r"who (?:played|plays|voiced|voices|is the voice of) (.+?) (?:in|on) (.+)", q
    ):
        role, name = m.groups()
        kind = "cast"
    elif m := re.fullmatch(r"who directed (.+)", q):
        kind = "director"
        name = m[1]
    elif m := re.fullmatch(
        r"(?:when|what year|in what year) (?:did|was|is|does) (.+?) (?:come out|released|made|first released|premiere|originally released)(?: in theaters)?",
        q,
    ):
        kind = "year"
        name = m[1]
    else:
        return None
    key = title(re.sub(r"^(?:the )?(?:movie|film) ", "", name))
    if not key:
        return None
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "select role,value,source from films where title=? and kind=?", (key, kind)
        ).fetchall()
    if role:
        target = title(role)
        exact = [r for r in rows if title(r[0]) == target]
        rows = exact or [
            r
            for r in rows
            if target and (" " + target + " ") in (" " + title(r[0]) + " ")
        ]
    if len({r[1] for r in rows}) == 1:
        r = rows[0]
        return r[1], r[2] + (" · " + r[0] if r[0] else "")


def respond(path, q, retrieve=rank13.related):
    from music15 import lookup

    match = movie(q) or lookup(q)
    if match:
        return f"{match[0]} — {match[1]}"
    with packs08.connect(path) as db:
        rows = retrieve(db, q)
        if not rows:
            return "No matching evidence."
        row = rows[0]
        return f"Possible answer: {row['value']}\nRelated training question: {row['subject']} {packs08.cite(db,row)}"
