"""Compare free generation with no tools, retrieval, or provided answer choices."""

from collections import Counter
from pathlib import Path
import json, sys, time
import lora99, qwen09
from benchmark09 import tally
from train06 import metrics, normalize


def sample(folder, start, count):
    exclude = {normalize(q) for q, _ in lora99.cases(folder, True)}
    cases = [
        (q, refs)
        for q, refs in lora99.cases(folder, False)
        if normalize(q) not in exclude
    ]
    if start < 0 or count <= 0 or len(cases) < start + count:
        raise ValueError("Invalid sample")
    return cases[start : start + count]


def grade(pred, refs):
    text = " " + normalize(pred) + " "
    return (
        max(metrics(pred, r)[0] for r in refs),
        any(" " + normalize(r) + " " in text for r in refs),
        max(metrics(pred, r)[1] for r in refs),
    )


def run(folder, adapter, start, count):
    rows = sample(folder, start, count)
    report = dict(start=start, count=count)
    results = []
    for key, path in [("base", None), ("adapted", adapter)]:
        engine = lora99.load(path)
        clock = time.monotonic()
        values = []
        stats = Counter()
        try:
            for q, refs in rows:
                engine.reset()
                pred = qwen09.complete(engine, lora99.messages(q), 32)
                values.append(grade(pred, refs))
                stats["words"] += len(pred.split())
                stats["empty"] += not bool(pred)
        finally:
            engine.close()
        results.append(values)
        report[key] = dict(
            seconds=round(time.monotonic() - clock, 2),
            mean_words=stats["words"] / count,
            empty=stats["empty"],
            mean_f1=sum(row[2] for row in values) / count,
        )
    for idx, k in enumerate(["exact", "contains"]):
        stats = report[k] = Counter()
        for a, b in zip(*results):
            tally(stats, a[idx], b[idx])
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
