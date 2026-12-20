"""Compare existing Coder selection with mirrored scoring."""

import sys, json, random
from pathlib import Path
from collections import Counter
import compare89, teacher11
from benchmark09 import tally


def run(path, start, count):
    cases = compare89.cases(path)[start : start + count]
    data = {}
    for row in json.loads(path.read_bytes()):
        data.setdefault(
            (row["question"].strip(), row["answer"].strip()), row["choices"]
        )
    rng = random.Random(90)
    rows = []
    for q, a in cases:
        opts = [x.strip() for x in data[q, a]]
        if len(opts) != len(set(opts)) or a not in opts:
            continue
        rng.shuffle(opts)
        rows.append((q, opts, opts.index(a)))
    import stable91

    e = teacher11.load()
    c = Counter()
    try:
        for q, opts, y in rows:
            old = int(teacher11.logits(e, q, opts).argmax())
            new = stable91.predict(e, q, opts)
            tally(c, old == y, new == y)
    finally:
        e.close()
    return dict(start=start, requested=count, paired=c)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
