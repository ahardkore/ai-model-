import time, json, sys
from pathlib import Path
from collections import Counter
import retry95, spans94, compare79, rank93, mobile20, train06
from benchmark09 import tally


def sample(source, start, count):
    _, cases = compare79.data(source)
    seen = {r[3] for r in cases[:2000] if r[3]}
    test = []
    for row in cases[2000:]:
        if row[3] in seen:
            continue
        if row[3]:
            seen.add(row[3])
        test.append(row)
        if len(test) == start + count:
            break
    assert len(test) == start + count
    return test[start:]


def run(source, db, start, count):
    net = mobile20.load()
    report = {k: Counter() for k in ("exact", "joint", "quote")}
    c = Counter()
    for q, opts, y, ref in sample(source, start, count):
        t = time.monotonic()
        rows = rank93.ranked(db, "test", q)
        a, s = retry95.scores(spans94.candidates(net, q, rows))
        c["base_seconds"] += time.monotonic() - t
        t = time.monotonic()
        other, z = retry95.retry(net, q, rows, a, s)
        b = retry95.decide(a, s, other, z)
        c["extra_seconds"] += time.monotonic() - t
        c["second_score"] += int(z is not None)

        def correct(hit):
            return bool(hit and train06.metrics(hit[0], opts[y])[0])

        if z is not None:
            tally(
                report.setdefault("always_switch", Counter()),
                correct(a),
                correct(other),
            )
        for hit in (a, b):
            if hit:
                assert hit[0] in hit[1] and any(
                    r[:-1] == hit[2][:-1] and hit[1] in r[-1] for r in rows
                )
        hits = list(map(correct, (a, b)))
        cited = [bool(h and h[1] in ref) for h in (a, b)]
        tally(report["exact"], *hits)
        tally(report["joint"], *(u and v for u, v in zip(hits, cited)))
        tally(report["quote"], *cited)
    return dict(start=start, report=report, checks=c)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
