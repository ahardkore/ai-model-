from pathlib import Path
import sys, json
from contextlib import closing
from collections import Counter
import train_adapt99 as train, adapt99, train06
from benchmark09 import tally


def grade(hit, refs):
    if not hit:
        return 0, 0
    value, quote, row = hit
    assert value in quote and quote in row[-1]
    return max(train06.metrics(value, r) for r in refs)


def run(path, start, count, mode):
    rows, cases = train.dataset(path, False)
    scores = Counter()
    checks = Counter()
    assert len(cases[start : start + count]) == count
    with closing(train.index(rows)) as db:
        for q, refs, body in cases[start : start + count]:
            pool = [("Given", body)] if mode == "given" else train.lookup(db, q)
            bundle = adapt99.candidates(q, pool) if pool else (None, [], None)
            old = bundle[0]
            new = adapt99.select(bundle)
            a, f = grade(old, refs)
            b, g = grade(new, refs)
            tally(scores, a, b)
            checks["old_f1_sum"] += f
            checks["new_f1_sum"] += g
            checks["first_source"] += bool(pool and pool[0][-1] == body)
            checks["selected_source"] += bool(new and new[2][-1] == body)
            checks["candidate_exact"] += any(grade(h, refs)[0] for h in bundle[1])
            checks["answered"] += bool(new)
    return dict(mode=mode, start=start, exact=scores, checks=checks)


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]),
            indent=2,
        )
    )
