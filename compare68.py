from pathlib import Path
from collections import Counter
import csv, sys, json, hashlib
from fractions import Fraction
import train67, math68, program10
from benchmark09 import tally


def run(folder):
    report = {}
    seen = set()
    scores = Counter()
    for split in ("train", "dev"):
        path = folder / (split + ".csv")
        report[split] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open() as f:
            for row in csv.DictReader(f):
                q = train67.restore(row)
                t, n = math68.parse(q)
                key = (tuple(t), tuple(n))
                if split == "train":
                    seen.add(key)
                    continue
                if key in seen:
                    scores["excluded"] += 1
                    continue
                seen.add(key)
                gold = Fraction(row["Answer"])
                hits = []
                for name, fn in [("old", program10.predict), ("new", math68.predict)]:
                    try:
                        result = fn(q)
                    except (ZeroDivisionError, ValueError):
                        result = None
                    scores[name + "_attempts"] += bool(result)
                    hits.append(bool(result and result[0] == gold))
                tally(scores, *hits)
    return dict(digests=report, results=scores)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
