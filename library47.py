"""Federated Wikipedia search, keeping the existing index intact."""

import hashlib, re, sqlite3, subprocess, sys, tempfile, json
from pathlib import Path
from contextlib import closing
import evidence16

INDEX = Path(__file__).resolve().parent / "simple47.db"
URL = "https://api.github.com/repos/rfugal/SimpleWikiCrawler/contents/simple_wiki_v1/simple_wiki_v1/spiders/passages.db?ref=647f2ba6026f697e10650091e4ff41b85b4ca42d"
SHA = "bf5158ea2f5b9ba7e3e2e07e976cca8918945b8ce24d8b4a570e30dd36f48e9e"


def build(path):
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                URL,
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Archive mismatch")
    with tempfile.TemporaryDirectory(dir=INDEX.parent) as folder:
        tmp = Path(folder) / "index.db"
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        ) as src, closing(sqlite3.connect(tmp)) as db:
            src.execute("pragma trusted_schema=off")
            db.execute(
                "create virtual table passages using fts5(title,body,source unindexed)"
            )
            db.executemany(
                "insert into passages values(?,?,?)",
                (
                    (title, re.sub(r"\[\d+\]", "", body), url)
                    for title, body, url in src.execute(
                        "select title,passage,link from passages"
                    )
                    if isinstance(body, str)
                    and isinstance(url, str)
                    and url.startswith("https://simple.wikipedia.org/wiki/")
                ),
            )
            db.commit()
            n, t = db.execute(
                "select count(*),count(distinct title) from passages"
            ).fetchone()
        tmp.replace(INDEX)
        return dict(passages=n, titles=t)


def search(q, db):
    terms = evidence16.terms(q)
    if not terms:
        return []
    query = " OR ".join(
        '"' + s + '"' for s in terms + [" ".join(p) for p in zip(terms, terms[1:], strict=False)]
    )
    subject = " ".join(
        evidence16.words(
            re.sub(
                r"^(?:what|who) (?:is|was|are|were) (?:an? |the )?",
                "",
                q.strip(),
                flags=re.I,
            )
        )[:16]
    )
    exact = (
        list(
            db.execute(
                "select cast(title as text),body,source from passages where passages match ? and title=? collate nocase limit 1",
                ('title : "' + subject + '"', subject),
            )
        )
        if subject
        else []
    )
    rows = list(
        db.execute(
            "select cast(title as text),body,source from passages where passages match ? order by bm25(passages,3,1,0) limit 8",
            (query,),
        )
    )

    return list(dict.fromkeys(exact + rows))[:8]


def merge(q, groups):
    terms = set(evidence16.terms(q))
    pool = {}
    for group in groups:
        for i, row in enumerate(group):
            title, body, _ = row
            hits = terms.intersection(evidence16.words(title + " " + body))
            score = (
                len(hits) + 0.5 / (1 + i) + int(set(evidence16.words(title)) == terms)
            )
            if body not in pool or score > pool[body][0]:
                pool[body] = (score, row)
    return [r for _, r in sorted(pool.values(), key=lambda x: -x[0])]


def lookup(q):
    groups = []
    for path in (evidence16.INDEX, INDEX):
        if path.is_file():
            with closing(sqlite3.connect(path)) as db:
                groups.append(search(q, db))
    return merge(q, groups)


def respond(q):
    rows = lookup(q)
    return (
        "\n\n".join(
            f"{title} · {source}\n{body[:750]}" for title, body, source in rows[:3]
        )
        or "No results. Build the local indexes with build16.py and library47.py."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(
            json.dumps(
                build(
                    Path(sys.argv[1])
                    if len(sys.argv) > 1
                    else Path(tmp) / "passages.db"
                ),
                indent=2,
            )
        )
