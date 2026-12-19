"""Optional name aliases and full-text search over the WikiBio training snapshot."""

import re, sqlite3, json
from contextlib import closing
import bio29

MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
DATE = rf"(?:\d{{1,2}} {MONTH} |{MONTH} \d{{1,2}},? )?\d{{4}}"


def aliases(title, summary):
    base = bio29.key(title.partition("(")[0])
    names = {base}
    intro = summary.partition("(")[0].strip(" ,")
    if len(intro) < 90 and re.fullmatch(r"""[\w .,'"’-]+""", intro):
        full = bio29.key(re.sub(r'"[^"]+"', "", intro))
        parts = full.split()
        if len(parts) >= 2 and base and parts[-1] == base.split()[-1]:
            names.add(full)
    for name in list(names):
        parts = name.split()
        if 3 <= len(parts) <= 5:
            names.add(" ".join([parts[0], *[p[0] for p in parts[1:-1]], parts[-1]]))
    return {n for n in names if len(n.split()) >= 2}


def build(path=bio29.INDEX):
    if not path.exists():
        raise FileNotFoundError("Run build29.py first")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("begin immediate")
        db.execute("drop table if exists aliases")
        db.execute("drop table if exists bios")
        db.execute("create table aliases(alias,person)")
        db.execute(
            "create virtual table bios using fts5(title,summary,content='people',content_rowid='id')"
        )
        db.execute("insert into bios(bios) values('rebuild')")
        db.executemany(
            "insert into aliases values(?,?)",
            (
                (name, num)
                for num, title, summary in db.execute(
                    "select id,title,summary from people"
                )
                for name in sorted(aliases(title, summary))
            ),
        )
        db.execute("create index by_alias on aliases(alias)")
        return db.execute("select count(*) from aliases").fetchone()[0]


def available(db):
    return bool(
        db.execute("select 1 from sqlite_master where name='aliases'").fetchone()
    )


def dates(summary):
    for block in re.findall(r"\(([^()]{1,170})\)", summary[:320].casefold()):
        s = block.split(";")[-1].strip()
        m = re.fullmatch(rf"(?:born )?({DATE})\s*(?:--|–|—|-)\s*({DATE})", s)
        if m:
            return dict(birth_date=m[1], death_date=m[2])
        m = re.fullmatch(rf"born ({DATE})", s)
        if m:
            return dict(birth_date=m[1])
    return {}


def lookup(q, path=bio29.INDEX):
    old = bio29.lookup(q, path, allow_title=True)
    if old or not path.is_file():
        return old
    text = bio29.key(q)
    for pattern, field in bio29.PATTERNS:
        m = re.fullmatch(pattern, text)
        if m:
            name = m[1]
            break
    else:
        name = text
        field = "summary"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "select id,title,summary,fields from people where name=? limit 2", (name,)
        ).fetchall()
        if not rows and available(db):
            rows = db.execute(
                "select id,title,summary,fields from aliases join people on person=id where alias=? limit 2",
                (name,),
            ).fetchall()
    if len(rows) != 1:
        return None
    num, title, summary, fields = rows[0]
    if name != bio29.key(title):
        # A missing qualifier or abbreviated name may identify a different person.
        if (
            "(" in title
            or len(name.split()) < 3
            or any(len(w) == 1 for w in name.split())
        ):
            return None
    value = (
        summary
        if field == "summary"
        else json.loads(fields).get(field) or dates(summary).get(field)
    )
    if not value:
        return None
    if "year" in text.split()[:3] and field.endswith("_date"):
        years = re.findall(r"\b\d{4}\b", value)
        if len(years) != 1:
            return None
        value = years[0]
    return (
        value,
        f'WikiBio · September 2015 · matched {title} · {field.replace("_"," ")} · https://en.wikipedia.org/?curid={num}',
    )


def search(q, path=bio29.INDEX):
    terms = list(dict.fromkeys(bio29.key(q).split()))[:10]
    if not terms:
        return "Use /biosearch followed by keywords."
    if not path.exists():
        return "Run python build29.py then python bio30.py."
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not available(db):
            return "Run python bio30.py to install biography search."
        matches = db.execute(
            "select id,title,substr(summary,1,260) from aliases join people on person=id where alias=? order by id limit 3",
            (bio29.key(q),),
        ).fetchall()
        query = " AND ".join('"' + t + '"' for t in terms)
        rows = db.execute(
            "select rowid,title,snippet(bios,1,'','','…',45) from bios where bios match ? order by bm25(bios,3,1) limit 3",
            (query,),
        ).fetchall()
        rows = list({r[0]: r for r in matches + rows}.values())[:3]
    return (
        "\n\n".join(
            f"WikiBio · September 2015 · {title}\n{body}\nhttps://en.wikipedia.org/?curid={num}"
            for num, title, body in rows
        )
        or "No matches. Try fewer keywords."
    )


def respond(q):
    hit = lookup(q)
    if hit:
        return "\n".join(hit)
    if not bio29.INDEX.is_file():
        return bio29.respond(q)
    return (
        "No unique record with that field. Try /biosearch with name or topic keywords."
    )


if __name__ == "__main__":
    print(build())
