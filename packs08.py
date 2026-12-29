"""Offline, versioned fact store. No network or external dependencies at runtime."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent / "packs"
CATALOG = json.loads((ROOT / "catalog.json").read_text())
DEFAULT = "packs.db"


class _PrologGuard:
    """Stream wrapper that rejects a DOCTYPE before the XML parser sees it.

    Observed bytes are scanned until the root element opens; a DOCTYPE is
    only legal in the prolog, so comment/PI padding cannot hide one from
    the scan. Rejecting internal entities removes the billion-laughs
    expansion vector from stdlib XML parsing of book/pack files.
    """

    def __init__(self, stream):
        self._stream = stream
        self._carry = b''
        self._done = False

    def read(self, size=-1):
        chunk = self._stream.read(size)
        if chunk and not self._done:
            data = chunk.encode('utf-8', 'ignore') if isinstance(chunk, str) else chunk
            buf = self._carry + data
            if b'<!DOCTYPE' in buf:
                raise ValueError('XML declares a DOCTYPE; entity declarations are not accepted')
            if re.search(rb'<[A-Za-z_:\xc2-\xf4]', buf):
                self._done = True
            else:
                self._carry = buf[-8:]
        return chunk

    def close(self):
        self._stream.close()


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=45)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS packs(name TEXT PRIMARY KEY,title,source,license,version,sha256,rows);
        CREATE TABLE IF NOT EXISTS facts(pack,subject,relation,value,ref,s,r,v);
        CREATE UNIQUE INDEX IF NOT EXISTS identity ON facts(pack,s,r,v,ref);
        CREATE INDEX IF NOT EXISTS subject ON facts(s,r);
        CREATE INDEX IF NOT EXISTS synonyms ON facts(v) WHERE r='synonym';
        CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(subject,relation,value,content=facts);
        CREATE TRIGGER IF NOT EXISTS add_fact AFTER INSERT ON facts BEGIN
          INSERT INTO terms(rowid,subject,relation,value) VALUES(new.rowid,new.subject,new.relation,new.value);
        END;
        CREATE TRIGGER IF NOT EXISTS del_fact AFTER DELETE ON facts BEGIN
          INSERT INTO terms(terms,rowid,subject,relation,value) VALUES('delete',old.rowid,old.subject,old.relation,old.value);
        END;
        """)
        with db:
            yield db
    finally:
        db.close()


def records(path):
    fmt = path.name.removesuffix(".gz").split(".")[-1]
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8-sig") as stream:
        if fmt == "csv":
            yield from csv.DictReader(stream)
        elif fmt == "jsonl":
            for line in stream:
                if line.strip():
                    yield json.loads(line)
        elif fmt == "json":
            yield from json.load(stream)
        elif fmt == "xml":
            for _, node in ElementTree.iterparse(_PrologGuard(stream)):
                if node.tag == "fact":
                    yield {child.tag: child.text for child in node}
                    node.clear()
        else:
            raise ValueError("Expected JSON, JSONL, CSV or XML")


def remove(db, name):
    db.execute("DELETE FROM facts WHERE pack=?", (name,))
    db.execute("DELETE FROM packs WHERE name=?", (name,))


def install(db, name, path=None, meta=None):
    if path is None:
        if name not in CATALOG:
            raise ValueError("Unknown bundled pack")
        meta = CATALOG[name]
        path = ROOT / (name + ".jsonl.gz")
    elif name in CATALOG or not re.fullmatch("[a-z0-9_-]+", name):
        raise ValueError("Choose an unused custom slug")
    if not meta or not all(meta.get(k) for k in ("title", "source", "license", "version")):
        raise ValueError("Title, source, license and version required")
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for b in iter(lambda: stream.read(65536), b""):
            hasher.update(b)
    digest = hasher.hexdigest()
    if meta.get("sha256", digest) != digest:
        raise ValueError("Checksum mismatch: " + name)
    params = (name, meta["title"], meta["source"], meta["license"], meta["version"], digest)
    if db.execute(
        "SELECT 1 FROM packs WHERE name=? AND title=? AND source=? AND license=? AND version=? AND sha256=?",
        params,
    ).fetchone():
        return "unchanged"
    db.execute("SAVEPOINT replace_pack")
    try:
        remove(db, name)
        count = 0
        for row in records(path):
            if not isinstance(row, dict):
                raise ValueError("Expected a list of fact objects")
            fields = [row.get(key) for key in ("subject", "relation", "value")]
            if any(not isinstance(x, (str, int, float)) or not str(x).strip() for x in fields):
                raise ValueError("Each record requires subject, relation and value")
            s, r, v = [" ".join(str(x).split()) for x in fields]
            count += db.execute(
                "INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?,?)",
                (name, s, r, v, str(row.get("ref") or ""), norm(s), norm(r), norm(v)),
            ).rowcount
        if not count:
            raise ValueError("Empty pack")
        db.execute("INSERT INTO packs VALUES(?,?,?,?,?,?,?)", (*params, count))
    except Exception:
        db.execute("ROLLBACK TO replace_pack")
        raise
    finally:
        db.execute("RELEASE replace_pack")
    return count


def inventory(path):
    with connect(path) as db:
        current = {r["name"]: dict(r) for r in db.execute("SELECT * FROM packs")}
    return [
        dict(
            current.get(k) or CATALOG[k],
            slug=k,
            installed=k in current,
            bundled=k in CATALOG,
            update=k in current and k in CATALOG and current[k]["sha256"] != CATALOG[k]["sha256"],
        )
        for k in sorted(current.keys() | CATALOG.keys())
    ]


def exact(db, topic, rel="", pack=""):
    sql = "SELECT * FROM facts WHERE s=?"
    args = [norm(topic)]
    if rel:
        sql += " AND r=?"
        args.append(norm(rel))
    if pack:
        sql += " AND pack=?"
        args.append(pack)
    return list(db.execute(sql + " ORDER BY r='synonym',pack='wordnet',rowid LIMIT 60", args))


def lookup(db, q, strict=False):
    pack = ""
    if q.startswith("@"):
        pack, _, q = q[1:].partition(" ")
    topic, _, rel = q.strip().rstrip("?.!").partition("|")
    # Match complete stored questions before stripping conversational wrappers.
    direct = exact(db, topic, rel, pack)
    if direct and (rel or strict or len(topic.split()) > 3):
        return direct
    topic = re.sub(
        r"^(?:what (?:is|are)|who is|define|tell me about) (?:an? |the )?", "", norm(topic)
    )
    if not topic:
        return []
    if not rel and " of " in topic:
        prop, entity = topic.split(" of ", 1)
        matches = exact(db, entity, prop, pack)
        if matches:
            return matches
    rows = direct or exact(db, topic, rel, pack)
    if strict:
        return rows
    # Expand one lexical hop, not the transitive closure of ambiguous words.
    aliases = db.execute(
        "SELECT v FROM facts WHERE s=? AND r='synonym' UNION SELECT s FROM facts WHERE v=? AND r='synonym' LIMIT 8",
        (topic, topic),
    )
    for (alias,) in aliases:
        rows.extend(exact(db, alias, rel, pack)[:3])
    if rows or rel:
        return rows
    words = [
        w
        for w in re.findall(r"\w+", topic)
        if w not in "a an the is in of to what for how does on".split()
    ][:10]
    if not words:
        return []
    query = " AND ".join('"' + w + '"' for w in words)
    return list(
        db.execute(
            """SELECT f.* FROM terms JOIN facts f ON f.rowid=terms.rowid
        WHERE terms MATCH ? AND (?='' OR f.pack=?) ORDER BY bm25(terms,8,3,1) LIMIT 15""",
            (query, pack, pack),
        )
    )


def cite(db, row):
    ver = db.execute("SELECT version FROM packs WHERE name=?", (row["pack"],)).fetchone()[0]
    return f"[{row['pack']} {ver} {row['ref'][:140]}]".replace(" ]", "]")


def diverse(rows):
    seen = set()
    later = []
    for row in rows:
        if row["pack"] in seen:
            later.append(row)
        else:
            seen.add(row["pack"])
            yield row
    yield from later


def evidence(path, q, strict=False):
    if not Path(path).is_file():
        return []
    with connect(path) as db:
        groups = {}
        for row in diverse(lookup(db, q, strict)):
            # Keep identical claims together but preserve independent citations.
            key = (row["s"], row["r"], row["value"])
            if key not in groups:
                if len(groups) == 4:
                    continue
                groups[key] = (f"{row['subject']} · {row['relation']}: {row['value'][:550]}", {})
            refs = groups[key][1]
            if row["pack"] not in refs:
                refs[row["pack"]] = cite(db, row)
        return [(" ".join(refs.values()), body) for body, refs in groups.values()]


def trace(db, q):
    entity, *relations = map(str.strip, q.split(">"))
    if not 1 <= len(relations) <= 6 or not all(relations):
        return "Use /chain subject > relation > relation"
    paths = [(entity, [])]
    for rel in relations:
        following = []
        for s, steps in paths:
            for row in exact(db, s, rel):
                following.append(
                    (row["value"], steps + [f"{s} → {rel} → {row['value'][:180]} {cite(db,row)}"])
                )
        paths = following[:8]
    return "\n".join(" ; ".join(steps) for _, steps in paths) or "No complete path."


def related(db, q, limit=3):
    """Rank similar training questions; a match is not a verified answer."""
    stop = set(
        "a about an and are as at be by did do does for from had has have how in is it of on or that the their this to was were what when where which who with".split()
    )
    words = set(re.findall(r"\w+", norm(q))) - stop
    if not words:
        return []
    # A bounded union of two longest significant terms keeps Pi latency down.
    rare = sorted(words, key=lambda w: (-len(w), w))[:2]
    query = "subject : (" + " OR ".join('"' + w + '"' for w in rare) + ")"
    rows = db.execute(
        """SELECT f.* FROM terms JOIN facts f ON f.rowid=terms.rowid
        WHERE terms MATCH ? AND f.pack='nq' ORDER BY bm25(terms,1,0,0) LIMIT 40""",
        (query,),
    )

    def score(r):
        candidate = set(re.findall(r"\w+", r["s"])) - stop
        return len(words & candidate) / len(words | candidate)

    return sorted(rows, key=score, reverse=True)[:limit]


def reply(path, text):
    cmd, _, q = text.partition(" ")
    if cmd == "/geo":
        import geo32
        return geo32.respond(q)
    if cmd == "/bio":
        import bio31
        return bio31.respond(q)
    if cmd in ("/bio30", "/biosearch"):
        import bio30
        return bio30.search(q) if cmd == '/biosearch' else bio30.respond(q)
    if cmd == "/bio29":
        import bio29
        return bio29.respond(q)
    if cmd in ("/fact64", "/fact65"):
        import dense64
        return dense64.respond(path,q,learned=cmd == "/fact65")
    if cmd in ("/fact48", "/fact63"):
        import fact48
        return fact48.respond(path,q,semantic=cmd == "/fact63")
    if cmd == "/fact46":
        import web46
        return web46.respond(path,q)
    if cmd == "/fact28":
        import facts14, rank28, dense28
        if not norm(q):
            return 'Use /fact28 followed by a question.'
        with connect(path) as db:
            digest = dense28.version(db)
            index = dense28.INDEX
            if not digest or not index.exists() or dense28.load(index,index.stat().st_mtime_ns)[0] != digest:
                return 'Install the nq pack and run python dense28.py to build the local index.'
        return facts14.respond(path, q, rank28.related)
    if cmd == "/fact":
        import facts14
        return facts14.respond(path, q)
    if cmd in ("/related", "/related09"):
        with connect(path) as db:
            if cmd == "/related09":
                from retrieval09 import related as semantic_related
            else:
                from rank13 import related as semantic_related
            hits = semantic_related(db, q)
            return (
                "Similar NQ training questions, not verified answers:\n"
                + "\n".join(f"{r['subject']} → {r['value']} {cite(db,r)}" for r in hits)
                if hits
                else "No related training questions."
            )
    if cmd == "/packs":
        return (
            "\n".join(
                f"{p['slug']} · {p['rows']} · {p['version']} · {p['license']} · {p['source']}"
                for p in inventory(path)
                if p["installed"]
            )
            or "No packs installed."
        )
    if cmd not in ("/know", "/comparefacts", "/chain"):
        return None
    if cmd == "/know":
        return (
            "\n\n".join(body + " " + src for src, body in evidence(path, q)) or "No matching facts."
        )
    with connect(path) as db:
        if cmd == "/chain":
            return trace(db, q)
        subject, _, rel = q.partition("|")
        if not rel.strip():
            return "Use /comparefacts subject | relation"
        rows = exact(db, subject, rel)
        if not rows:
            return "No matching facts."
        verdict = (
            "Different recorded values (not necessarily contradictory)"
            if len({r["value"] for r in rows}) > 1
            else "One recorded value"
        )
        return verdict + ":\n" + "\n".join(r["value"][:300] + " " + cite(db, r) for r in rows[:12])


def examples(db, names):
    for name in names:
        for r in db.execute("SELECT * FROM facts WHERE pack=? ORDER BY rowid", (name,)):
            prompt = (
                r["subject"]
                if r["relation"] in ("answer", "worked solution")
                else f"{r['relation']} of {r['subject']}?"
            )
            yield dict(user=prompt, assistant=r["value"], source=cite(db, r))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=DEFAULT)
    parser.add_argument(
        "action", choices=["list", "install", "remove", "import", "ask", "export", "train"]
    )
    parser.add_argument("items", nargs="*")
    parser.add_argument("--file", type=Path)
    for field in ("title", "source", "license", "version"):
        parser.add_argument("--" + field)
    parser.add_argument("--limit", type=int, default=32)
    parser.add_argument("--steps", type=int, default=900)
    parser.add_argument("--base", type=Path, help="Existing compatible chat NPZ for fine-tuning")
    args = parser.parse_args()
    if args.action == "list":
        print(json.dumps(inventory(args.db), indent=2))
        return
    if args.action == "ask":
        print(reply(args.db, "/know " + " ".join(args.items)))
        return
    with connect(args.db) as db:
        if args.action == "import":
            if len(args.items) != 1 or not args.file:
                parser.error("Provide one slug and --file")
            print(install(db, args.items[0], args.file, vars(args)))
        elif args.action == "install":
            for name in args.items or CATALOG:
                print(name, install(db, name), flush=True)
        elif args.action == "remove":
            for name in args.items:
                remove(db, name)
        elif args.action == "export":
            for row in examples(db, args.items):
                print(json.dumps(row, ensure_ascii=False))
        elif args.action == "train":
            from itertools import islice
            from self_train import build

            if not args.file:
                parser.error("Provide new snapshot directory with --file")
            if args.limit <= 0:
                parser.error("--limit must be positive")
            selected = list(
                islice(
                    (
                        x
                        for x in examples(db, args.items)
                        if len((x["user"] + x["assistant"]).encode()) < 80
                    ),
                    args.limit,
                )
            )
            rows = [dict(user=x["user"], assistant=x["assistant"]) for x in selected]
            build(args.db, "packs", args.file, args.steps, base=args.base, rows=rows)
            (args.file / "sources.json").write_text(
                json.dumps(
                    dict(
                        examples=[x["source"] for x in selected],
                        packs=[
                            dict(row)
                            for row in db.execute("SELECT * FROM packs")
                            if row["name"] in args.items
                        ],
                    ),
                    indent=2,
                )
                + "\n"
            )


if __name__ == "__main__":
    main()
