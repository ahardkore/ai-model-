"""Build a local passage database from pinned Wikipedia text only."""

import gzip, json, hashlib, tempfile, subprocess, sqlite3, sys
from pathlib import Path
from contextlib import closing
from evidence16 import INDEX

SOURCES = [
    (
        "wiki16.gz",
        "maxsun/WikipediaSummaries/contents/wiki.json.gz?ref=742526bd07957f63afa370a38957d99f7baa5bc2",
        "dfb0e947c78a06a45e5a07dae39b8cb23be29b6a5d972f612348fac176ca744f",
    ),
    (
        "train-v1.1.json",
        "rajpurkar/SQuAD-explorer/contents/dataset/train-v1.1.json?ref=master",
        "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955",
    ),
]


def passages(folder):
    for name, url, digest in SOURCES:
        path = folder / name
        if not path.exists():
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    "https://api.github.com/repos/" + url,
                    "-o",
                    str(path),
                ],
                check=True,
            timeout=900,
            )
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Checksum mismatch: " + name)
        if name.endswith(".gz"):
            with gzip.open(path) as f:
                summaries = json.load(f)["summary"]
            for title, text in summaries.items():
                tokens = (text or "").split()
                for i in range(0, len(tokens), 120):
                    if i and i + 24 >= len(tokens):
                        break
                    yield title, " ".join(tokens[i : i + 144]), "Wikipedia"
        else:
            for article in json.loads(path.read_bytes())["data"]:
                for p in article["paragraphs"]:
                    yield article["title"].replace("_", " "), p[
                        "context"
                    ], "SQuAD train"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=INDEX.parent) as folder:
        path = Path(folder) / "wiki.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute(
                "create virtual table passages using fts5(title,body,source unindexed)"
            )
            db.executemany(
                "insert into passages values(?,?,?)",
                passages(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(folder)),
            )
            db.commit()
            print(
                db.execute(
                    "select source,count(*),count(distinct title) from passages group by source"
                ).fetchall()
            )
        path.replace(INDEX)
