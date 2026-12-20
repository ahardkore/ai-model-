"""Paired top-three excerpt coverage, reusing identical relevance scores."""

import json, sys, hashlib
from pathlib import Path
from collections import Counter
import sources98, prose99, cross74
from train06 import normalize


def run(path, start, n):
    raw = path.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f15567f38099f3615f5b8a685c0aef449c11ad90d3da3735e8d1b98115b40616"
    )
    if not prose99.INDEX.is_file():
        raise FileNotFoundError(prose99.INDEX)
    cross74.load()
    stats = Counter()
    for line in raw.splitlines()[start : start + n]:
        row = json.loads(line)
        q = row["question"]
        refs = {normalize(a) for a in row["answer"] if normalize(a)}
        rows = sources98.ranked(q)
        prior = [r for r in rows if not r[2].startswith("Wikipedia contributors")]

        def matches(items):
            return any(
                " " + a + " "
                in " " + normalize(str(t) + " " + sources98.excerpt(q, b)) + " "
                for t, b, _ in items
                for a in refs
            )

        stats["total"] += 1
        stats["new_source_visible"] += rows[:3] != prior[:3]
        stats["displayed"] += matches(sources98.displayed(rows))
        for k in (1, 3):
            a = matches(prior[:k])
            b = matches(rows[:k])
            stats[f"old_{k}"] += a
            stats[f"new_{k}"] += b
            stats[f"fixed_{k}"] += b and not a
            stats[f"lost_{k}"] += a and not b
    print(json.dumps(dict(start=start, stats=stats), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
