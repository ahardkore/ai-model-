"""Exact, source-attributed lookups over the WikiMovies movie fact graph.

This indexes only fact triples, never the upstream generated QA pairs. Exact
subject resolution is mandatory; ambiguous titles and conflicting singleton
facts cause abstention.
"""

import csv
import hashlib
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import infobox99

INDEX = Path(__file__).with_name("moviefacts99.db")
SHA = "55d00298f9c0e9c7e895c883681ab308b54ce486a10383cee39c3f6682524ed7"
REVISION = "c1482f7657bcfce3c18a1dc62d044c77ccd9d990"
SOURCE = "WikiMovies fact graph · FastKGQA · CC BY 3.0"
RELATIONS = {
    "directed_by": "director",
    "written_by": "screenwriter",
    "has_genre": "genre",
    "starred_actors": "actor",
    "release_year": "release year",
    "in_language": "language",
}


def key(text):
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").casefold()))


def _question(question):
    parsed = infobox99.parse_question(question)
    if parsed and parsed[0] in {"director", "screenwriter", "genre"}:
        return parsed[0], parsed[1]
    q = " ".join(question.strip().rstrip("?.! ").split())
    patterns = (
        ("actor", r"(?:who|which actors?) (?:starred|stars|appeared|appears) in (.+)"),
        ("release year", r"(?:what|which) (?:is )?(?:the )?(?:release )?year of (.+)"),
        ("language", r"(?:what|which) language is (.+) in"),
    )
    for relation, pattern in patterns:
        if match := re.fullmatch(pattern, q, re.I):
            return relation, match[1].strip()
    return


def build(source_file, path=INDEX):
    """Atomically build from the pinned wiki-entities triples file."""
    source_file = Path(source_file)
    with source_file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected WikiMovies fact graph")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        target = Path(folder) / "facts.db"
        with closing(sqlite3.connect(target)) as db, db:
            db.executescript(
                "CREATE TABLE facts(subject_key TEXT,subject TEXT,relation TEXT,object TEXT,"
                "PRIMARY KEY(subject_key,subject,relation,object)) WITHOUT ROWID;"
                "CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT) WITHOUT ROWID;"
                "CREATE INDEX subject_lookup ON facts(subject_key,relation);"
            )
            count = 0
            with source_file.open(encoding="utf-8", newline="") as stream:
                for subject, obj, raw_relation in csv.reader(stream, delimiter="\t"):
                    relation = RELATIONS.get(raw_relation)
                    subject = " ".join(subject.split())
                    obj = " ".join(obj.split())
                    subject_key = key(subject)
                    if not relation or not subject_key or not obj or len(obj) > 200:
                        continue
                    if any(ord(char) < 32 for char in subject + obj):
                        continue
                    db.execute(
                        "INSERT OR IGNORE INTO facts VALUES(?,?,?,?)",
                        (subject_key, subject, relation, obj),
                    )
                    count += 1
            count = db.execute("SELECT count(*) FROM facts").fetchone()[0]
            if count < 100000:
                raise ValueError(f"Unexpectedly small WikiMovies graph: {count}")
            db.executemany(
                "INSERT INTO metadata VALUES(?,?)",
                [("source_sha256", SHA), ("revision", REVISION), ("facts", str(count)), ("source", SOURCE)],
            )
            db.execute("CREATE INDEX facts_relation_lookup ON facts(subject_key,relation,subject)")
        target.replace(path)
    return count


def answer(question, path=INDEX):
    parsed = _question(question)
    if not parsed or not Path(path).is_file():
        return
    relation, subject = parsed
    subject_key = key(subject)
    if not subject_key or len(subject_key) > 160:
        return
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT DISTINCT subject,object FROM facts WHERE subject_key=? AND relation=?",
            (subject_key, relation),
        ).fetchall()
    titles = {row[0] for row in rows}
    if len(titles) != 1:
        return
    objects = sorted({row[1] for row in rows}, key=str.casefold)
    if not objects or len(objects) > 8:
        return
    # Do not collapse different singleton claims into a guessed answer. Multi-value
    # relations are returned as an explicitly attributed list rather than one pick.
    value = objects[0] if len(objects) == 1 else "; ".join(objects)
    title = next(iter(titles))
    return f"{value} — {title} · {SOURCE} · upstream snapshot {REVISION}"


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit("Usage: python moviefacts99.py /path/to/wiki_entities_kb_splitted.txt")
    print(build(Path(sys.argv[1])))
