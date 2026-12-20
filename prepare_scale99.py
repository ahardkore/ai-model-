"""Build compact offline inputs. Hugging Face Datasets is build-only; never fetch Hub code."""

import os, hashlib, json, gzip, sys
from pathlib import Path
import bio31

ROOT = Path(__file__).parent / "releases/v0.99-scale"


def stream(path, sha, columns=None):
    from datasets import load_dataset, Features, Value

    path = path.resolve(strict=True)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise ValueError("Unexpected source checksum")
    kind = {".csv": "csv", ".jsonl": "json", ".parquet": "parquet"}[path.suffix]
    opts = {}
    if columns:
        opts["features"] = Features({col: Value("string") for col in columns})
    return load_dataset(
        kind, data_files={"train": [str(path)]}, split="train", streaming=True, **opts
    )


def save(file, rows):
    count = 0
    with file.open("wb") as f, gzip.GzipFile(
        filename="", mode="wb", fileobj=f, mtime=0
    ) as z:
        for item in rows:
            z.write(
                (
                    json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n"
                ).encode()
            )
            count += 1
    print(file.name, count)


def prepare(path):
    import geonamescache

    source = Path(geonamescache.__file__).parent / "data/cities500.json"
    with source.open("rb") as f:
        if (
            hashlib.file_digest(f, "sha256").hexdigest()
            != "6d45823ea84ee6471a754c5894ffb00bc1314ab5467616352964f1e59fa385dd"
        ):
            raise ValueError("Expected geonamescache 3.0.0")
    cols = "type qid date sitelinks label desc image dateDeath place territory country coordinates".split()
    rows = stream(path, bio31.SHA, cols)
    save(
        ROOT / "people.jsonl.gz",
        (
            [
                r[k] or ""
                for k in (
                    "qid",
                    "label",
                    "date",
                    "dateDeath",
                    "place",
                    "country",
                    "desc",
                )
            ]
            for r in rows
            if r["type"] == "person" and r["label"]
        ),
    )
    db = geonamescache.GeonamesCache(min_city_population=500)
    save(
        ROOT / "population.jsonl.gz",
        (
            [c["geonameid"], c["population"]]
            for c in db.get_cities().values()
            if c["population"] > 0
        ),
    )


def aliases():
    # Preserve city IDs, not inferred labels. The atlas builder verifies the joins.
    import geonamescache, geo32

    db = geonamescache.GeonamesCache(min_city_population=500)
    for city in db.get_cities().values():
        primary = geo32.key(city["name"])
        for key in sorted({geo32.key(v) for v in city["alternatenames"]}):
            if (
                len(key) >= 4
                and key != primary
                and key.isascii()
                and key.replace(" ", "").isalpha()
            ):
                yield [key, city["geonameid"]]


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
    save(ROOT / "aliases.jsonl.gz", aliases())
