import csv, sys, json, hashlib
from collections import defaultdict
from pathlib import Path
import prizes99


def audit(file, source):
    assert (
        hashlib.sha256(file.read_bytes()).hexdigest()
        == "4a82ce9250e0f7fea1fa1df63f8bf793b053f61e13acc7536b66f65342af616a"
    )
    assert (
        hashlib.sha256(source.read_bytes()).hexdigest()
        == "525fea47a760eb9951bd5116849897d4c332a424535ccc1b638c85c46439e901"
    )
    ids = defaultdict(set)
    refs = defaultdict(set)
    with source.open() as stream:
        for r in csv.DictReader(stream):
            ids[" ".join((r["Firstname"] + " " + r["Surname"]).split())].add(r["id"])
    with file.open() as stream:
        for r in csv.DictReader(stream):
            refs[r["prize_year"], r["category"]].add(r["laureate_id"])
    hits = 0
    for (year, cat), target in refs.items():
        result = (
            prizes99.answer(f"Who won the Nobel Prize in {cat} in {year}?")
            .splitlines()[0]
            .split("; ")
        )
        hits += (
            all(len(ids[n]) == 1 for n in result)
            and set.union(*(ids[n] for n in result)) == target
        )
    return dict(groups=len(refs), id_sets_match=hits)


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:]))))
