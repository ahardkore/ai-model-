"""Produce the standalone Goodbooks title index, CC BY-SA 4.0."""

import csv, sys, gzip, json, hashlib, re
from pathlib import Path
import geo32


def build(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "4d21d0e0433128657c752e3a3d0405ac0ec11675d6c70c64cb0abf4ab1acb76a"
    ):
        raise ValueError("Unexpected Goodbooks snapshot")
    titles = {}
    aliases = {}
    with path.open() as stream:
        for r in csv.DictReader(stream):
            author = r["authors"].split(",")[0].strip()
            num = int(r["goodreads_book_id"])
            for title in (r["original_title"], r["title"]):
                if not title:
                    continue
                key = geo32.key(title)
                if key:
                    titles.setdefault(key, {}).setdefault(author, num)
                base = geo32.key(re.split(r" \(|: ", title)[0])
                if base and base != key:
                    aliases.setdefault(base, {}).setdefault(author, num)
    out = Path(__file__).parent / "releases/v0.86/catalog.json.gz"
    out.write_bytes(
        gzip.compress(
            json.dumps(
                aliases | titles, ensure_ascii=False, separators=(",", ":")
            ).encode(),
            mtime=0,
        )
    )
    print(len(aliases | titles))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
