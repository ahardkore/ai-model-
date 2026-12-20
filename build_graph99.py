"""Build compact source snapshots, not question/answer pairs."""

import csv, hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).parent / "releases/v0.99-graph"


def rows(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(path)
    with path.open(encoding="utf8", newline="") as stream:
        yield from csv.DictReader(stream)


def build(folder):
    companies = []
    for r in rows(
        folder / "spgraph",
        "9b18a208255f2f566073fdf8ac9be52e87ada1520d180fb648799db873858a38",
    ):
        companies.append(
            [
                r[k]
                for k in (
                    "Symbol",
                    "Security",
                    "GICS Sector",
                    "GICS Sub-Industry",
                    "Headquarters Location",
                    "Founded",
                    "Exchange",
                    "CIK",
                )
            ]
        )
    people = []
    for r in rows(
        folder / "ihuertaz",
        "525fea47a760eb9951bd5116849897d4c332a424535ccc1b638c85c46439e901",
    ):
        people.append(
            [
                r["id"],
                " ".join((r["Firstname"] + " " + r["Surname"]).split()),
                r["Born country code"],
                r["Born country"],
                r["Year"],
                r["Category"],
            ]
        )
    for name, data in [("companies", companies), ("laureates", people)]:
        (ROOT / (name + ".json")).write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
