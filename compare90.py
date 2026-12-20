"""Score original choices and reversed order for identical trivia questions."""

import sys, json, random
from pathlib import Path
from collections import Counter
import compare89, qwen09, teacher11, choice10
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
    baseline = [choice10.predict(q, opts) == y for q, opts, y in rows]
    report = {}
    scores = []
    for mod in (qwen09, teacher11):
        e = mod.load()
        c = Counter()
        hits = []
        try:
            for old, (q, opts, y) in zip(baseline, rows):

                def predict(options):
                    if mod is teacher11:
                        return int(mod.logits(e, q, options).argmax())
                    return mod.predict(e, q, options)

                first = predict(opts)
                second = len(opts) - 1 - predict(opts[::-1])
                hits.append(first == y)
                tally(c, old, first == y)
                c["reverse_correct"] += second == y
                c["changed"] += first != second
                c["both_correct"] += first == second == y
        finally:
            e.close()
        scores.append(hits)
        report[mod.NAME] = c
    paired = Counter()
    for a, b in zip(*scores):
        tally(paired, a, b)
    return dict(start=start, requested=count, models=report, small_vs_coder=paired)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
