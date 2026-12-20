"""Disk-backed typed facts. Standalone rebuild from the bundled local snapshots."""

from contextlib import closing, contextmanager
from pathlib import Path
import argparse, sqlite3, json, gzip, zipfile, tempfile, re, datetime
import travel99, geo32

ROOT = Path(__file__).parent / "releases/v0.99-scale"
INDEX = Path(__file__).with_name("atlas99.db")
SCHEMA = """
CREATE TABLE nodes(id TEXT PRIMARY KEY, label TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE edges(subject TEXT, relation TEXT, value TEXT, target TEXT, PRIMARY KEY(subject,relation,value,target)) WITHOUT ROWID;
CREATE TABLE aliases(name TEXT, subject TEXT, PRIMARY KEY(name,subject)) WITHOUT ROWID;
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
"""


def lines(file):
    with gzip.open(ROOT / file, "rt", encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def date(text):
    try:
        return datetime.date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return ""


def records():
    for code, c in geo32.atlas()[0].items():
        facts = [("capital", x, "") for x in c["capital"]] + [
            ("language", x, "") for x in c["languages"]
        ]
        facts += [("currency code", x, "") for x in c["currency"]] + [
            ("currency", x, "") for x in c["currency"].values()
        ]
        facts += [("region", c["region"], ""), ("subregion", c["subregion"], "")]
        yield "iso:" + code, c["name"], "mledoze/countries · 6c664e0", facts
    with closing(sqlite3.connect("")) as lookup:
        lookup.execute("CREATE TABLE pop(id INTEGER PRIMARY KEY,n INTEGER)")
        lookup.executemany("INSERT INTO pop VALUES(?,?)", lines("population.jsonl.gz"))
        with zipfile.ZipFile(travel99.ROOT / "cities.zip") as z:
            for part in z.namelist():
                for name, code, admin, lat, lon, tz, ident in json.loads(z.read(part)):
                    facts = [
                        ("latitude", str(lat), ""),
                        ("longitude", str(lon), ""),
                        ("time zone", tz, ""),
                    ]
                    if code in geo32.atlas()[0]:
                        facts.append(("country", travel99.country(code), "iso:" + code))
                    if code == "US" and admin in travel99.states():
                        facts.append(("state", travel99.states()[admin], ""))
                    pop = lookup.execute(
                        "SELECT n FROM pop WHERE id=?", (ident,)
                    ).fetchone()
                    if pop:
                        facts.append(("population", str(pop[0]), ""))
                    yield "geo:" + str(ident), name, travel99.GEO, facts
    for ident, label, birth, death, place, nation, desc in lines("people.jsonl.gz"):
        if not re.fullmatch(r"Q\d+", ident):
            continue
        facts = [
            ("birth date", date(birth), ""),
            ("death date", date(death), ""),
            ("description", desc, ""),
        ]
        for item in place.split("|"):
            facts.append(("birth place", item, ""))
        for item in nation.split("|"):
            c = geo32.resolve(item)
            facts.append(
                (
                    "birth country",
                    c["name"] if c else item,
                    "iso:" + c["alpha2"] if c else "",
                )
            )
        yield ident, label, "Wikidata · 01fade archive ed58036", facts


def build(path=INDEX, rows=None):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / "facts.db"
        with closing(sqlite3.connect(new)) as db, db:
            db.execute("PRAGMA cache_size=-16384")
            db.execute("PRAGMA journal_mode=OFF")
            db.executescript(SCHEMA)
            for ident, label, source, facts in records() if rows is None else rows:
                if not ident or not label or not source:
                    raise ValueError("Missing identity or source")
                db.execute(
                    "INSERT OR IGNORE INTO nodes VALUES(?,?,?,?)",
                    (ident, label, geo32.key(label), source),
                )
                db.executemany(
                    "INSERT OR IGNORE INTO edges VALUES(?,?,?,?)",
                    ((ident, r, v.strip(), dest) for r, v, dest in facts if v.strip()),
                )
            if rows is None:
                db.executemany(
                    "INSERT INTO aliases VALUES(?,?)",
                    (
                        (key, "geo:" + str(ident))
                        for key, ident in lines("aliases.jsonl.gz")
                    ),
                )
                if db.execute(
                    "SELECT 1 FROM aliases a LEFT JOIN nodes n ON n.id=a.subject WHERE n.id IS NULL LIMIT 1"
                ).fetchone():
                    raise ValueError("Unknown city alias")
            db.execute("CREATE INDEX names ON nodes(name)")
            if db.execute(
                "SELECT 1 FROM edges e LEFT JOIN nodes n ON n.id=e.target WHERE target!='' AND n.id IS NULL LIMIT 1"
            ).fetchone():
                raise ValueError("Dangling target")
            counts = dict(
                db.execute("SELECT relation,count(*) FROM edges GROUP BY relation")
            )
            stats = dict(
                aliases=db.execute("SELECT count(*) FROM aliases").fetchone()[0],
                nodes=db.execute("SELECT count(*) FROM nodes").fetchone()[0],
                edges=sum(counts.values()),
                relations=counts,
            )
            if not stats["edges"]:
                raise ValueError("Empty dataset")
            db.execute("INSERT INTO metadata VALUES(?,?)", ("stats", json.dumps(stats)))
        new.replace(path)
    return stats


@contextmanager
def connect(path=INDEX):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        yield db


def resolve(db, entity):
    name, _, region = entity.partition(",")
    if re.fullmatch(r"(?:Q\d+|geo:\d+|iso:[A-Z]{2})", name):
        return [name]
    rows = [
        r[0]
        for r in db.execute("SELECT id FROM nodes WHERE name=?", (geo32.key(name),))
    ]
    if region:
        region = region.strip()
        country = geo32.resolve(region)
        keys = {geo32.key(region), geo32.key(travel99.states().get(region.upper(), ""))}
        if country:
            keys.add(geo32.key(country["name"]))
        rows = [
            n
            for n in rows
            if any(
                geo32.key(v) in keys
                for v, in db.execute(
                    "SELECT value FROM edges WHERE subject=? AND relation in ('state','country')",
                    (n,),
                )
            )
        ]
    return rows


def follow(db, entity, path):
    if not 1 <= len(path) <= 6:
        return
    ids = resolve(db, entity)
    proof = []
    for rel in path:
        hits = []
        for ident in ids:
            hits.extend(
                db.execute(
                    "SELECT n.id,n.label,n.source,e.value,e.target FROM edges e JOIN nodes n ON e.subject=n.id WHERE e.subject=? AND e.relation=?",
                    (ident, rel),
                )
            )
        if not hits:
            return
        if len(hits) != 1:
            return (
                "Multiple records: "
                + "; ".join(
                    f"{label} ({ident}): {v}" for ident, label, src, v, dest in hits[:6]
                )
                + " · specify an ID or location."
            )
        ident, label, src, v, dest = hits[0]
        proof.append(f"{label} → {rel} → {v} [{src} · {ident}]")
        ids = [dest] if dest else []
    return v + "\n" + "\n".join(proof)


def query(text, path=INDEX):
    if not path.is_file():
        return "Run python scale99.py to build the local atlas."
    with connect(path) as db:
        if text == "stats":
            return db.execute(
                "SELECT value FROM metadata WHERE key='stats'"
            ).fetchone()[0]
        name, *steps = map(str.strip, text.split(">"))
        return (
            follow(db, name, [x.casefold() for x in steps])
            or "No complete path. Try /graph atlas Tokyo, Japan > country > currency code"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=INDEX)
    print(json.dumps(build(parser.parse_args().output), indent=2))
