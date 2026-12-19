"""Stream only aligned WikiBio train files. Keep validation and test out of search."""

import sys, re, json, sqlite3, zipfile, tempfile
from pathlib import Path
from contextlib import closing
import fetch29, bio29

FIELD = re.compile(
    r"(birth_date|birth_place|death_date|death_place|birth_name|nationality)_\d+:(.+)"
)


def tidy(s):
    s = (
        s.replace("-lrb-", "(")
        .replace("-rrb-", ")")
        .replace("``", '"')
        .replace("''", '"')
    )
    return re.sub(r" +([.,;:!?)])", r"\1", s).replace("( ", "(").strip()


def records(z):
    def lines(ext):
        with z.open("wikipedia-biography-dataset/train/train." + ext) as f:
            for row in f:
                yield row.decode().strip()

    sentences = lines("sent")
    for num, title, box, count in zip(
        *(lines(k) for k in ("id", "title", "box", "nb")), strict=True
    ):
        summary = tidy(" ".join(next(sentences) for _ in range(int(count))))
        fields = {}
        for item in box.split("\t"):
            if m := FIELD.fullmatch(item):
                fields.setdefault(m[1], []).append(m[2])
        title = tidy(title)
        yield int(num), bio29.key(title), title, summary, json.dumps(
            {k: tidy(" ".join(v)) for k, v in fields.items()}, ensure_ascii=False
        )
    if next(sentences, None) is not None:
        raise ValueError("Misaligned sentences")


def build(archive, target=bio29.INDEX):
    if not archive.exists():
        fetch29.fetch(archive)
    fetch29.verify(archive)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        path = Path(tmp) / "people.db"
        with zipfile.ZipFile(archive) as z, closing(sqlite3.connect(path)) as db:
            db.execute(
                "create table people(id integer primary key,name,title,summary,fields)"
            )
            db.executemany("insert into people values(?,?,?,?,?)", records(z))
            db.execute("create index names on people(name)")
            db.commit()
            print(
                db.execute(
                    "select count(*),count(distinct name) from people"
                ).fetchone()
            )
        path.replace(target)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "wiki.zip")
