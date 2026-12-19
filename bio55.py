"""Resolve a recent cited biography and compute completed years from full dates."""

import re, sqlite3
from contextlib import closing
from datetime import datetime
import bio29, bio30, bio31


def date(text):
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%B %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass


def age(start, end):
    if end < start:
        raise ValueError("Date precedes birth")
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def previous(recent):
    if not recent:
        return None
    answer = recent[0][1]
    if answer.startswith("Conflicting dates"):
        return None
    ids = set(
        re.findall(
            r"^WikiBio · September 2015 · .*?https://en.wikipedia.org/\?curid=(\d+)$",
            answer,
            re.M,
        )
    )
    if not ids:
        qids = set(
            re.findall(
                r"^Wikidata archive · .*?https://www\.wikidata\.org/wiki/(Q[0-9]+)$",
                answer,
                re.M,
            )
        )
        return qids.pop() if len(qids) == 1 else None
    if len(ids) != 1 or not bio29.INDEX.is_file():
        return None
    with closing(
        sqlite3.connect(bio29.INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        row = db.execute("select title from people where id=?", (ids.pop(),)).fetchone()
    return row[0] if row else None


def route(text, recent):
    q = text.strip().rstrip("?.!")
    name = None
    if m := re.fullmatch(r"who (?:is|was) (.+)", q, re.I):
        hit = bio30.lookup(q) or bio31.lookup(q)
        if hit:
            return "Biography", "\n".join(hit)
    if m := re.fullmatch(
        r"how old (?:was|were) (.+?) (?:on (.+)|when (?:he|she|they) died|at death)",
        q,
        re.I,
    ):
        name = m[1]
        name = previous(recent) if name.lower() in ("he", "she", "they") else name
        if not name:
            return None
        birth = bio31.respond(f"When was {name} born?")
        start = date(birth.splitlines()[0])
        death = bio31.respond(f"When did {name} die?")
        died = date(death.splitlines()[0])
        end = date(m[2]) if m[2] else died
        if not start or not end or end < start or (died and end > died):
            return None
        sources = birth if m[2] else birth + "\n" + death
        return (
            "Biographical calculation",
            f"{age(start,end)} years old · {name} · {start} to {end}\n{sources}",
        )
    if re.fullmatch(
        r"(?:(?:when|where|what year|in what year) (?:was|were|did) (?:he|she|they) (?:born|die)|what (?:was|is) (?:his|her|their) birth name|what nationality (?:was|is) (?:he|she|they))",
        q,
        re.I,
    ):
        name = previous(recent)
        if not name:
            return None
        query = re.sub(
            r"\b(?:he|she|they|his|her|their)\b", lambda _: name, q, flags=re.I
        )
        query = re.sub(r"\bwere\b", "was", query, flags=re.I)
        if bio30.lookup(query) or bio31.lookup(query):
            return "Biography follow-up", bio31.respond(query)
    return None
