from collections import Counter
from pathlib import Path
import json, sys
from benchmark09 import tally
import rank93, paragraph83, book81, compare79, mobile20, train06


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
        if len(test) == count:
            break
    assert len(test) == count
    report = {k: Counter() for k in ("top1", "top3", "exact", "joint", "quote")}
    net = mobile20.load()
    for q, opts, y, ref in test:
        lex = paragraph83.candidates(db, "test", q)
        ranked = rank93.ranked(db, "test", q)
        if ref:
            for k in (1, 3):
                tally(
                    report[f"top{k}"],
                    *(
                        any(row[-1] == ref for row in group[:k])
                        for group in (lex, ranked)
                    ),
                )
        a = book81.select(db, "test", q)
        b = book81.read(net, q, ranked)
        for hit in (a, b):
            if hit:
                assert hit[0] in hit[1] and hit[1] in hit[2][-1]
        correct = [bool(hit and train06.metrics(hit[0], opts[y])[0]) for hit in (a, b)]
        cited = [bool(hit and hit[1] in ref) for hit in (a, b)]
        tally(report["exact"], *correct)
        tally(report["quote"], *cited)
        tally(report["joint"], *(u and v for u, v in zip(correct, cited)))
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), indent=2
        )
    )
