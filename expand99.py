"""Atomic, optional DBpedia prose index for offline retrieval."""

from contextlib import closing
from pathlib import Path
import csv, io, sqlite3, tarfile, hashlib, tempfile, sys
import evidence97

INDEX = Path(__file__).with_name("dbpedia99.db")
SHA = "cad5773f85d7501bb2783833768bc624641cdddf7056000a06f12bcd0239a310"


def passages(file):
    with file.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected DBpedia archive")
    with tarfile.open(file) as tar:
        for split in ("train", "test"):
            with io.TextIOWrapper(
                tar.extractfile("dbpedia_csv/" + split + ".csv"), encoding="utf8"
            ) as f:
                for _, title, body in csv.reader(f):
                    if title.strip() and body.strip():
                        yield title.strip(), body.strip(), "DBpedia 2014"


def build(file, path=INDEX):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / "new.db"
        with closing(sqlite3.connect(target)) as db, db:
            db.execute(
                "CREATE VIRTUAL TABLE passages USING fts5(title,body,source unindexed,tokenize='porter unicode61')"
            )
            db.executemany("INSERT INTO passages VALUES(?,?,?)", passages(file))
            count = db.execute("SELECT count(*) FROM passages").fetchone()[0]
            if count != 630000:
                raise ValueError(count)
            db.execute("INSERT INTO passages(passages) VALUES('optimize')")
        target.replace(path)
    return count


def candidates(q, old):
    if not INDEX.is_file():
        return old
    fresh = evidence97.shortlist(q, INDEX)
    return list(dict.fromkeys(old + fresh[:5]))


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
