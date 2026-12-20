from pathlib import Path
import json, sys
from collections import Counter
import evidence97, compare89, train06


def run(path, start, count):
    cases = compare89.cases(path)[start : start + count]
    stats = Counter()
    for q, ref in cases:
        rows = evidence97.shortlist(q)
        hit, score = evidence97.answer(q, rows)
        stats["total"] += 1
        stats["available"] += any(
            " " + train06.normalize(ref) + " "
            in " " + train06.normalize(t + " " + b) + " "
            for t, b, _ in rows
        )
        if not hit:
            continue
        v, quote, row = hit
        assert v in quote and quote in row[-1]
        em, f1 = train06.metrics(v, ref)
        stats["exact"] += em
        stats["f1_sum"] += f1
        for k in [-5, 0, 3, 5, 7]:
            if score >= k:
                stats[f"at_{k}"] += 1
                stats[f"correct_{k}"] += em
    return dict(start=start, results=stats)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
