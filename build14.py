"""Build optional local film fact index from pinned data, never extract repo files."""

import csv, io, gzip, hashlib, json, sqlite3, tarfile, sys, subprocess, tempfile
from pathlib import Path
from contextlib import closing
from facts14 import INDEX, title

SOURCES = [
    (
        "prust/wikipedia-movie-data",
        "cef043a7263498604cd4b26feb84af059a950391",
        "b9f6b2c06da1e88df8f8ff15ee25413980c6880b2bba92c195d6862acfc8fe37",
        "movies.json",
    ),
    (
        "sanu0004/Movie-Recommendation-System",
        "4661984df2030dbdbf3ee1d4f833fe15f1e51110",
        "bd153c20d413ffd5fb97494b6ddb27ae98ca18497be7c3de6582c28ab65d424d",
        "tmdb_5000_credits.gz",
    ),
]


def fetch(folder, i):
    repo, rev, digest, name = SOURCES[i]
    path = folder / ("credits14.tgz" if i else "movies14.tgz")
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                f"https://codeload.github.com/{repo}/tar.gz/{rev}",
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Archive mismatch")
    with tarfile.open(path) as tar:
        return tar.extractfile(repo.split("/")[1] + "-" + rev + "/" + name).read()


def rows(folder):
    for film in json.loads(fetch(folder, 0)):
        yield title(film["title"]), "year", "", str(
            film["year"]
        ), "Wikipedia movie data · " + film["title"]
    csv.field_size_limit(2000000)
    for film in csv.DictReader(
        io.TextIOWrapper(
            gzip.GzipFile(fileobj=io.BytesIO(fetch(folder, 1))), encoding="utf8"
        )
    ):
        key = title(film["title"])
        source = "TMDB " + film["movie_id"] + " · " + film["title"]
        for actor in json.loads(film["cast"]):
            if actor["character"]:
                yield key, "cast", actor["character"], actor["name"], source
        for person in json.loads(film["crew"]):
            if person["job"] == "Director":
                yield key, "director", "", person["name"], source


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=INDEX.parent) as tmp:
        path = Path(tmp) / "films.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute("create table films(title,kind,role,value,source)")
            db.executemany(
                "insert into films values(?,?,?,?,?)",
                rows(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp)),
            )
            db.execute("create index lookup on films(title,kind)")
            db.commit()
            print(
                db.execute("select kind,count(*) from films group by kind").fetchall()
            )
        path.replace(INDEX)
