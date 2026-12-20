"""Build a small, attributed FTS index of licensed Wikipedia infobox fields."""

import hashlib
import json
import sqlite3
import tempfile
import re
from contextlib import closing
from pathlib import Path

INDEX = Path(__file__).with_name("infobox99.db")
SHA = "8fa80621cbdad2e1d5420a6d1ad450d59fb3ed6a9caa29404ca1e2a25844f519"
LICENSE = "CC-BY-SA-4.0"
FIELD_ALIASES = {
    "screenwriter": {"screenwriter", "screenplay by", "written by", "writer"},
    "director": {"director", "directed by"},
    "producer": {"producer", "produced by"},
    "genre": {"genre", "genres", "music genre"},
    "author": {"author", "authors"},
    "composer": {"composer", "composers", "composer(s)", "music by", "composed by"},
    "occupation": {"occupation", "occupations", "occupation(s)", "profession"},
    "father": {"father"},
    "mother": {"mother"},
    "country": {"country", "country of origin"},
    "capital": {"capital"},
    "place of birth": {"place of birth", "birthplace", "born"},
    "sport": {"sport", "sports"},
    "religion": {"religion"},
}


def _key(text):
    text = (text or "").casefold().replace("(s)", "s")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def parse_question(question):
    """Recognize direct relation questions and return a normalized field and exact subject."""
    q = " ".join(question.strip().rstrip("?.! ").split())
    if not q or q.startswith("/"):
        return
    aliases = [(rel, alias) for rel, values in FIELD_ALIASES.items() for alias in values]
    # Possessive forms: What is Ada Lovelace's occupation?
    m = re.fullmatch(r"(?:what|who|which)\s+(?:is|was|are)\s+(.+?)[’']s\s+(.+)", q, re.I)
    if m:
        field = _key(m[2])
        for rel, alias in aliases:
            if field == _key(alias):
                return rel, m[1].strip()
    # Standard entity-of-relation forms, e.g. "Who directed Hamlet?" / "Who is the director of Hamlet?"
    for rel, alias in aliases:
        field = re.escape(alias).replace(r"\ ", r"\s+")
        patterns = [
            rf"^(?:who|what|which)\b.*?\b{field}\b.*?\b(?:of|for|about)\s+(.+)$",
            rf"^(?:who|what|which)\s+(?:is|was|are)\s+(?:the\s+)?{field}\s+(?:of|for)\s+(.+)$",
        ]
        for pattern in patterns:
            m = re.match(pattern, q, re.I)
            if m:
                return rel, m[1].strip()
    # Active voice variants, with explicit verb-to-field mapping.
    verbs = {"directed": "director", "wrote": "screenwriter", "authored": "author", "composed": "composer", "produced": "producer"}
    for verb, rel in verbs.items():
        m = re.match(rf"^(?:who|what)\s+(?:was\s+)?{verb}\s+(.+)$", q, re.I)
        if m:
            return rel, m[1].strip()
    # Questions with the requested field before a copula: "What genre is X?", "In what country is X?"
    m = re.match(r"^(?:what|which|in what)\s+(.+?)\s+(?:is|was|are)\s+(.+)$", q, re.I)
    if m:
        field = _key(m[1])
        for rel, alias in aliases:
            if field == _key(alias):
                return rel, m[2].strip()
    # Birth-place template: "In what city was Ada born?"
    m = re.match(r"^(?:in what|where)\s+(?:city|town|place)\s+was\s+(.+?)\s+born$", q, re.I)
    if m:
        return "place of birth", m[1].strip()


def answer(question, path=INDEX):
    parsed = parse_question(question)
    if not parsed or not path.is_file():
        return
    relation, subject = parsed
    if not subject or len(subject) > 160:
        return
    aliases = {_key(x) for x in FIELD_ALIASES[relation]}
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT title,body,source FROM passages WHERE lower(title)=lower(?)",
            (subject,),
        ).fetchall()
    matches = []
    for title, body, source in rows:
        field_value = body.rsplit(" — ", 1)[-1]
        field, sep, value = field_value.partition(":")
        value = value.strip()
        if sep and _key(field) in aliases and value:
            matches.append((title, value, source))
    values = {value.casefold() for _, value, _ in matches}
    if len(values) != 1:
        return
    title, value, source = matches[0]
    return f"{value} — {title} · {source}"


def fields(title, raw):
    """Flatten named infobox fields into short, title- and section-grounded text."""
    try:
        boxes = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return

    def walk(parts, section=""):
        for item in parts or []:
            kind = item.get("type")
            if kind == "section":
                name = " ".join((item.get("name") or "").split())
                yield from walk(item.get("has_parts"), name or section)
            elif kind == "field":
                name = " ".join((item.get("name") or "").split())
                value = " ".join((item.get("value") or "").split())
                if name and value and len(value) <= 700:
                    context = f"{section} — " if section and section.casefold() != title.casefold() else ""
                    yield f"{context}{name}: {value}"
            else:
                yield from walk(item.get("has_parts"), section)

    for box in boxes:
        yield from walk(box.get("has_parts"))


def records(file):
    import pyarrow.parquet as pq

    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected licensed Wikipedia snapshot")
    for batch in pq.ParquetFile(file).iter_batches(
        128, columns=["name", "version.identifier", "license", "infoboxes"]
    ):
        for row in batch.to_pylist():
            title = " ".join((row.get("name") or "").split())
            licenses = row.get("license") or []
            if not title or not any(x.get("identifier") == LICENSE for x in licenses):
                continue
            revision = row.get("version") or {}
            revision = revision.get("identifier")
            if not revision:
                continue
            source = (
                "Wikipedia contributors · CC BY-SA 4.0 · "
                "https://en.wikipedia.org/w/index.php?oldid=" + str(revision)
            )
            for body in fields(title, row.get("infoboxes")):
                yield title, body, source


def build(file, path=INDEX):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        target = Path(folder) / "new.db"
        with closing(sqlite3.connect(target)) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(title,body,source unindexed,tokenize='porter unicode61')"
            )
            db.executemany("INSERT INTO passages VALUES(?,?,?)", records(file))
            count = db.execute("SELECT count(*) FROM passages").fetchone()[0]
            if count < 10000:
                raise ValueError(f"Too few licensed infobox fields: {count}")
            db.execute("INSERT INTO passages(passages) VALUES('optimize')")
        target.replace(path)
    return count


if __name__ == "__main__":
    import sys

    print(build(Path(sys.argv[1])))
