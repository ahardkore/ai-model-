"""Wikidata snapshot supplement. Do not silently reconcile incompatible dates."""

import csv, datetime, hashlib, re, sqlite3, subprocess, sys, tempfile
from contextlib import closing
from pathlib import Path
import bio29, bio30

INDEX = Path(__file__).resolve().parent / "people31.db"
URL = "https://api.github.com/repos/01fade/birthday-buddies/contents/wikidata/archive/births_20_1900-2021.csv?ref=ed580369dbf4a8248e4a6d97299fde2bf5815fff"
SHA = "feae613d391437b2949ea692a4ce945595dd85dc3dfb188861f83649f342cb43"


def date(value):
    try:
        return datetime.date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return ""


def records(stream):
    for r in csv.DictReader(stream):
        if (
            r["type"] == "person"
            and re.fullmatch("Q[0-9]+", r["qid"])
            and r["label"]
            and date(r["date"])
        ):
            yield (
                bio29.key(r["label"]),
                r["label"],
                r["qid"],
                date(r["date"]),
                date(r["dateDeath"]),
                r["place"],
                r["desc"],
            )


def build(source, target=INDEX):
    if not source.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                URL,
                "-o",
                str(source),
            ],
            check=True,
        timeout=900,
        )
    if hashlib.sha256(source.read_bytes()).hexdigest() != SHA:
        raise ValueError("Source checksum mismatch")
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        path = Path(folder) / "people.db"
        with closing(sqlite3.connect(path)) as db, source.open(
            encoding="utf8", newline=""
        ) as stream:
            db.execute(
                "create table entries(name,label,qid,birth_date,death_date,birth_place,summary)"
            )
            db.executemany("insert into entries values(?,?,?,?,?,?,?)", records(stream))
            db.execute("create index by_name on entries(name)")
            db.execute("create index by_id on entries(qid)")
            db.commit()
            print(
                db.execute(
                    "select count(*),count(distinct qid),count(distinct name) from entries"
                ).fetchone()
            )
        path.replace(target)


def lookup(q, path=INDEX):
    if not path.exists():
        return None
    text = bio29.key(q)
    for pattern, field in bio29.PATTERNS:
        m = re.fullmatch(pattern, text)
        if m:
            name = m[1]
            break
    else:
        name = text
        field = "summary"
    if field not in ("birth_date", "death_date", "birth_place", "summary"):
        return None
    by_id = bool(re.fullmatch(r"q\d+", name))
    column = "qid" if by_id else "name"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            f"select distinct qid,label,{field} from entries where {column}=? limit 2",
            (name.upper() if by_id else name,),
        ).fetchall()
    if len(rows) != 1:
        return None
    qid, label, value = rows[0]
    if not value:
        return None
    if field.endswith("_date") and "year" in text.split()[:3]:
        value = value[:4]
    return (
        value,
        f'Wikidata archive · {label} · {field.replace("_"," ")} · https://www.wikidata.org/wiki/{qid}',
    )


def conflict(first, second):
    if not first or not second or " date ·" not in second[1]:
        return False
    a, b = first[0].lower(), second[0]
    years = re.findall(r"\b\d{4}\b", a)
    if years and b[:4] not in years:
        return True
    if len(b) == 10:
        for fmt in ("%d %B %Y", "%B %d, %Y", "%Y-%m-%d"):
            try:
                return datetime.datetime.strptime(a, fmt).date().isoformat() != b
            except ValueError:
                continue
    return False


def respond(q):
    primary = bio30.lookup(q)
    extra = lookup(q)
    if not extra:
        return "\n".join(primary) if primary else bio30.respond(q)
    if not primary:
        return "\n".join(extra)
    if " date ·" in extra[1]:
        years = re.findall(r"\b\d{4}\b", primary[0])
        year = extra[0][:4]
        if conflict(primary, extra):
            return (
                "Conflicting dates or different people; check both records:\n"
                + "\n".join((*primary, *extra))
            )
        if years == [year]:
            return "\n".join(primary) + "\nYear also listed by " + extra[1]
    return "\n".join(primary)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "people.csv")
