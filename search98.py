from pathlib import Path
from collections import Counter
import json, sys
import sources98, compare89, library47, train06
from benchmark09 import tally


def run(path, start, count):
    report = {k: Counter() for k in ("first", "three")}
    sample = compare89.cases(path)[start : start + count]
    assert len(sample) == count
    for q, ref in sample:
        old = [f"{t} {b[:750]}" for t, b, _ in library47.lookup(q)[:3]]
        new = [f"{t} {sources98.excerpt(q,b)}" for t, b, _ in sources98.ranked(q)[:3]]
        target = " " + train06.normalize(ref) + " "
        for name, k in [("first", 1), ("three", 3)]:
            tally(
                report[name],
                *(
                    any(
                        target in " " + train06.normalize(text) + " "
                        for text in group[:k]
                    )
                    for group in (old, new)
                ),
            )
    return dict(start=start, contains=report)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
