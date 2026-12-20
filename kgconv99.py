"""Optional offline factual lookup over KGConv's Wikidata root-neighbourhood graph.

Only Wikidata triples and their labels are indexed. Generated question text,
answers and model weights are not imported. Besides known relations, exact
property labels in simple possessive/of question forms are supported.
"""

import hashlib
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import infobox99
from train06 import normalize

INDEX = Path(__file__).with_name("kgconv99.db")
LABELS_SHA = "c5ce41823ad2b99fa2b4c9b4633f821b0ddb6214916ecfd6c583f9283bfe5162"
PREFERRED_SHA = "bda3b1033774d27b48428ea3414838528a392e727e96446a5a18facba7a0b890"
NEIGHBOURHOODS_SHA = "1541cda856c89f7d0d91fd5700281696d3146682b641e1e52f5ea2948bf2607e"
REVISION = "b742dfe733f9d4951c00ba06f044a51cdabb7f5d"
SOURCE = "Wikidata CC0 · KGConv root-neighbourhood graph CC BY 4.0"


def _check(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Unexpected KGConv source file: " + str(path))


def _valid_id(value, prefix):
    return isinstance(value, str) and re.fullmatch(prefix + r"[0-9]+", value) is not None


def build(root, path=INDEX):
    """Build from the pinned KGConv data files; no question-answer pairs are read."""
    data = Path(root) / "data"
    labels_file = data / "labels.json"
    preferred_file = data / "preferred_labels.json"
    neighbourhoods_file = data / "root_neighbourhoods.json"
    _check(labels_file, LABELS_SHA)
    _check(preferred_file, PREFERRED_SHA)
    _check(neighbourhoods_file, NEIGHBOURHOODS_SHA)
    labels = json.loads(labels_file.read_text(encoding="utf-8"))
    preferred = json.loads(preferred_file.read_text(encoding="utf-8"))
    neighbourhoods = json.loads(neighbourhoods_file.read_text(encoding="utf-8"))

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        target = Path(folder) / "facts.db"
        with closing(sqlite3.connect(target)) as db, db:
            db.executescript(
                "CREATE TABLE facts(subject TEXT,property TEXT,object TEXT,"
                "PRIMARY KEY(subject,property,object)) WITHOUT ROWID;"
                "CREATE TABLE entities(id TEXT PRIMARY KEY,label TEXT NOT NULL) WITHOUT ROWID;"
                "CREATE TABLE aliases(alias TEXT,entity TEXT,label TEXT,"
                "PRIMARY KEY(alias,entity)) WITHOUT ROWID;"
                "CREATE TABLE properties(id TEXT,alias TEXT,"
                "PRIMARY KEY(id,alias)) WITHOUT ROWID;"
                "CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT) WITHOUT ROWID;"
                "CREATE INDEX alias_lookup ON aliases(alias);"
                "CREATE INDEX property_lookup ON properties(alias);"
                "CREATE INDEX fact_lookup ON facts(subject,property);"
            )
            for triples in neighbourhoods.values():
                for triple in triples:
                    if len(triple) == 3:
                        subject, prop, obj = triple
                        if _valid_id(subject, "Q") and _valid_id(prop, "P") and _valid_id(obj, "Q"):
                            db.execute("INSERT OR IGNORE INTO facts VALUES(?,?,?)", (subject, prop, obj))
            count = db.execute("SELECT count(*) FROM facts").fetchone()[0]
            if count < 100000 or len(neighbourhoods) < 10000:
                raise ValueError(f"Unexpected KGConv graph size: {count}/{len(neighbourhoods)}")
            used_entities = {
                row[0] for row in db.execute("SELECT subject FROM facts")
            } | {row[0] for row in db.execute("SELECT object FROM facts")}
            used_properties = {row[0] for row in db.execute("SELECT DISTINCT property FROM facts")}
            db.executemany(
                "INSERT INTO entities VALUES(?,?)",
                ((qid, preferred[qid]) for qid in sorted(used_entities) if qid in preferred),
            )
            alias_rows = []
            for qid in used_entities:
                for label in labels.get(qid, ()):
                    key = normalize(label)
                    if key:
                        alias_rows.append((key, qid, preferred.get(qid, label)))
            db.executemany("INSERT OR IGNORE INTO aliases VALUES(?,?,?)", alias_rows)
            property_rows = []
            for pid in used_properties:
                for label in labels.get(pid, ()):
                    key = normalize(label)
                    if key:
                        property_rows.append((pid, key))
            db.executemany("INSERT OR IGNORE INTO properties VALUES(?,?)", property_rows)
            db.executemany(
                "INSERT OR IGNORE INTO properties VALUES(?,?)",
                ((pid, normalize(label)) for pid in used_properties if (label := preferred.get(pid))),
            )
            db.executemany(
                "INSERT INTO metadata VALUES(?,?)",
                [("revision", REVISION), ("triples", str(count)), ("roots", str(len(neighbourhoods))), ("source", SOURCE)],
            )
        target.replace(path)
    return count


def _generic_question(question):
    """Extract exact property/entity pairs from simple possessive and of-forms."""
    q = " ".join(question.strip().rstrip("?.! ").split())
    patterns = (
        (r"^(?:what|who|which|when|where)\s+(?:is|was|are|were)\s+(.+?)[’']s\s+(.+)$", True),
        (r"^(?:what|who|which|when|where)\s+(?:is|was|are|were)\s+(?:the\s+)?(.+?)\s+of\s+(.+)$", False),
    )
    for pattern, possessive in patterns:
        if match := re.fullmatch(pattern, q, re.I):
            if possessive:
                return match[2].strip(), match[1].strip()
            return match[1].strip(), match[2].strip()


def answer(question, path=INDEX):
    parsed = infobox99.parse_question(question)
    if parsed is None:
        parsed = _generic_question(question)
    if not parsed or not Path(path).is_file():
        return
    relation, subject = parsed
    subject_key = normalize(subject)
    if not subject_key:
        return
    aliases = {normalize(x) for x in infobox99.FIELD_ALIASES.get(relation, {relation})}
    aliases.add(normalize(relation))
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        subject_ids = {
            row["entity"] for row in db.execute(
                "SELECT DISTINCT entity FROM aliases WHERE alias=?", (subject_key,)
            )
        }
        if len(subject_ids) != 1:
            return
        property_ids = {
            row["id"] for row in db.execute(
                "SELECT DISTINCT id FROM properties WHERE alias IN ("
                + ",".join("?" for _ in aliases) + ")", tuple(sorted(aliases))
            )
        }
        if not property_ids:
            return
        facts = []
        for pid in sorted(property_ids):
            facts.extend(db.execute(
                "SELECT f.subject,f.property,f.object,e.label FROM facts f "
                "JOIN entities e ON e.id=f.object WHERE f.subject=? AND f.property=?",
                (next(iter(subject_ids)), pid),
            ).fetchall())
    values = {row["object"] for row in facts}
    if len(values) != 1:
        return
    row = facts[0]
    return f"{row['label']} — Wikidata {row['subject']} · {row['property']} · {row['object']} · {SOURCE}"


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit("Usage: python kgconv99.py /path/to/KGConv")
    print(build(Path(sys.argv[1])))
