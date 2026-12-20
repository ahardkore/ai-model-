"""Offline award and biography lookup."""

import csv, datetime, hashlib, json, re, sys, unicodedata
from functools import lru_cache
from pathlib import Path
import bio99

FILE = Path(__file__).resolve().parent / "releases/v0.99-prizes/records.json"


def build(file):
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "525fea47a760eb9951bd5116849897d4c332a424535ccc1b638c85c46439e901"
    ):
        raise ValueError("Unexpected archive")
    records = {}
    with file.open() as stream:
        for r in csv.DictReader(stream):
            name = " ".join((r["Firstname"] + " " + r["Surname"]).split())
            if not name:
                continue
            record = records.setdefault(r["id"], [name, r["Born"], r["Died"], []])
            record[3].append([r["Year"], r["Category"]])
    FILE.write_text(json.dumps(list(records.values()), ensure_ascii=False))


def norm(name):
    return " ".join(
        re.findall(
            "[a-z0-9]+",
            "".join(
                c
                for c in unicodedata.normalize("NFKD", name.casefold())
                if not unicodedata.combining(c)
            ),
        )
    )


@lru_cache(None)
def index():
    names = {}
    awards = {}
    for record in json.loads(FILE.read_text()):
        name, b, d, events = record
        key = norm(name)
        parts = key.split()
        for k in {key, " ".join(parts[:: len(parts) - 1]) if len(parts) > 2 else key}:
            names.setdefault(k, []).append(record)
        for y, c in events:
            awards.setdefault((y, c.casefold()), []).append(name)
    return names, awards


def resolve(name):
    key = norm(name)
    parts = key.split()
    names = index()[0]
    hits = names.get(key, [])
    if not hits and len(parts) > 2:
        hits = [
            r
            for r in names.get(parts[0] + " " + parts[-1], [])
            if len(norm(r[0]).split()) == 2 or norm(r[0]).split()[1][0] == parts[1][0]
        ]
    if len(hits) == 1:
        return hits[0]


def answer(text):
    q = text.strip().rstrip("?.").casefold()
    m = re.fullmatch(
        r"(when|what year|in what year|on what date) (?:was (.+) born|did (.+) die)", q
    )
    if m:
        name = m[2] or m[3]
        record = resolve(name)
        if record:
            person, b, d, _ = record
            if person.casefold() != name and name in bio99.index():
                return bio99.answer(text)
            try:
                date = datetime.date.fromisoformat(d if m[3] else b)
            except ValueError:
                return bio99.answer(text)
            value = (
                str(date.year)
                if "year" in m[1]
                else date.strftime("%B %d, %Y").replace(" 0", " ")
            )
            label = "Possible match: " if person.casefold() != name else ""
            return f"{value}\n[{label}{person} · Nobel laureates]"
        return bio99.answer(text)
    m = re.fullmatch(
        r"who (?:won|received) (?:the )?(?:(\d{4}) )?nobel (?:([a-z ]+) prize|prize (?:in|for) ([a-z ]+?))(?: in (\d{4}))?",
        q,
    )
    if m and bool(m[1]) != bool(m[4]):
        year = m[1] or m[4]
        cat = m[2] or m[3]
        cat = {
            "physiology or medicine": "medicine",
            "economic sciences": "economics",
        }.get(cat, cat)
        people = index()[1].get((year, cat))
        if people:
            return "; ".join(people) + f"\n[Nobel laureates · {cat} {year}]"
    m = re.fullmatch(
        r"(?:when|what year|in what year) did (.+) (?:win|receive) (?:a|the) nobel (?:prize(?: (?:in|for) ([a-z ]+))?|([a-z ]+) prize)",
        q,
    )
    if m and (r := resolve(m[1])):
        cat = m[2] or m[3]
        events = sorted((y, c) for y, c in r[3] if not cat or cat == c.casefold())
        if events:
            return (
                "; ".join(y for y, c in events)
                + f"\n[{r[0]} · "
                + ", ".join(c for y, c in events)
                + "]"
            )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
