import csv, sys, json, hashlib
from pathlib import Path
from fractions import Fraction
from collections import Counter
from benchmark09 import tally
import train67, math68, roles71


def run(paths, solver=roles71.predict):
    seen = set()
    scores = {key: Counter() for key in ("all", "single", "multiple")}
    excluded = 0
    for path in paths:
        with path.open() as f:
            for row in csv.DictReader(f):
                q = train67.restore(row)
                t, n = math68.parse(q)
                key = tuple(t), tuple(n)
                if path != paths[-1]:
                    seen.add(key)
                    continue
                if key in seen:
                    excluded += 1
                    continue
                seen.add(key)
                gold = Fraction(row["Answer"])
                hits = []
                for fn in (math68.predict, solver):
                    try:
                        r = fn(q)
                    except (ZeroDivisionError, ValueError):
                        r = None
                    hits.append(bool(r and r[0] == gold))
                for group in (
                    "all",
                    "multiple" if len(row["Equation"].split()) >= 5 else "single",
                ):
                    tally(scores[group], *hits)
                    scores[group]["attempts"] += bool(r)
    return dict(
        sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],
        excluded=excluded,
        results=scores,
    )


if __name__ == "__main__":
    print(json.dumps(run(list(map(Path, sys.argv[1:]))), indent=2))
