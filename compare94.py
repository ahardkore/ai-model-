from collections import Counter
from pathlib import Path
import json, sys
from benchmark09 import tally
import spans94, rank93, compare79, mobile20, train06


def run(source, db, count):
    _, cases = compare79.data(source)
    seen = {r[3] for r in cases[:2000] if r[3]}
    test = []
    for row in cases[2000:]:
        if row[3] in seen:
            continue
        if row[3]:
            seen.add(row[3])
        test.append(row)
        if len(test) == 300 + count:
            break
    assert len(test) == 300 + count
    report = {k: Counter() for k in ("exact", "joint", "quote")}
    net = mobile20.load()
    checks = Counter()
    for q, opts, y, ref in test[300:]:
        rows = rank93.ranked(db, "test", q)
        a, hits, x = spans94.candidates(net, q, rows)
        b = spans94.choose(a, hits, x)
        checks["pool_contains_answer"] += any(
            train06.metrics(v, opts[y])[0] for v, _, _ in hits
        )
        checks["reranked"] += bool(hits)
        for key, hit in zip(("old", "new"), (a, b)):
            if hit:
                assert hit[0] in hit[1] and hit[1] in hit[2][-1]
                checks[key + "_f1_sum"] += float(train06.metrics(hit[0], opts[y])[1])
                checks[key + "_quoted"] += 1
        correct = [bool(hit and train06.metrics(hit[0], opts[y])[0]) for hit in (a, b)]
        cited = [bool(hit and hit[1] in ref) for hit in (a, b)]
        tally(report["exact"], *correct)
        tally(report["quote"], *cited)
        tally(report["joint"], *(u and v for u, v in zip(correct, cited)))
    return dict(report=report, checks=checks)


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), indent=2
        )
    )
