"""Build a local SQLite index of revision-attributed Wikipedia paragraphs."""

import hashlib, json, sqlite3, sys, tempfile
from pathlib import Path
from contextlib import closing

INDEX = Path(__file__).with_name("prose99.db")
SHA = "8fa80621cbdad2e1d5420a6d1ad450d59fb3ed6a9caa29404ca1e2a25844f519"


def paragraphs(parts):
    for item in parts:
        if item.get("type") == "paragraph" and item.get("value"):
            yield item["value"].strip()
        yield from paragraphs(item.get("has_parts") or [])


def records(file):
    import pyarrow.parquet as pq

    with file.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected Wikipedia snapshot")
    for batch in pq.ParquetFile(file).iter_batches(
        128,
        columns=[
            "name",
            "url",
            "version.identifier",
            "sections",
            "abstract",
            "license",
        ],
    ):
        for row in batch.to_pylist():
            if not row["name"] or not any(
                x["identifier"] == "CC-BY-SA-4.0" for x in row["license"] or []
            ):
                continue
            src = (
                "Wikipedia contributors · CC BY-SA 4.0 · https://en.wikipedia.org/w/index.php?oldid="
                + str(row["version"]["identifier"])
            )
            text = ""
            parts = list(paragraphs(json.loads(row["sections"] or "[]")))
            for paragraph in parts or [row["abstract"] or ""]:
                if len(text) + len(paragraph) > 950 and text:
                    yield row["name"], text, src
                    text = ""
                text = (text + " " + paragraph).strip()
            if text:
                yield row["name"], text, src


def build(file, path=INDEX):
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / "index"
        with closing(sqlite3.connect(tmp)) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(title,body,source unindexed,tokenize='porter unicode61')"
            )
            db.executemany("INSERT INTO passages VALUES(?,?,?)", records(file))
            counts = db.execute(
                "SELECT count(*),count(distinct source) FROM passages"
            ).fetchone()
            if not counts[0]:
                raise ValueError("No passages")
        tmp.replace(path)
    return counts


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
