"""Paired raw generator comparison. No Grove routing, answer choices or search."""

import json, sys, time
from pathlib import Path
from collections import Counter
import general99, teacher11
from compare89 import cases, PROFILE, normalize, tally
from train06 import metrics


def run(data, model, start, count):
    rows = cases(data)[start : start + count]
    if start < 0 or count < 1 or len(rows) != count:
        raise ValueError("Bad range")
    scores = []
    results = {}
    for name in ["coder", "general"]:
        engine = teacher11.load() if name == "coder" else general99.load(model)
        start_time = time.monotonic()
        values = []
        try:
            for q, ref in rows:
                messages = [
                    dict(role="system", content=PROFILE),
                    dict(role="user", content=q),
                ]
                prediction = (
                    teacher11.complete(engine, messages, limit=32)
                    if name == "coder"
                    else general99.complete(engine, messages)
                )
                p, r = normalize(prediction), normalize(ref)
                values.append(
                    (
                        p == r,
                        f" {r} " in f" {p} ",
                        metrics(prediction, ref)[1],
                        len(p.split()),
                    )
                )
        finally:
            engine.close()
        scores.append(values)
        results[name] = dict(
            seconds=round(time.monotonic() - start_time, 2),
            mean_f1=round(sum(v[2] for v in values) / count, 4),
            mean_words=sum(v[3] for v in values) / count,
        )
    for idx, key in enumerate(["exact", "contains"]):
        report = results[key] = Counter()
        for a, b in zip(*scores):
            tally(report, a[idx], b[idx])
    return dict(start=start, count=count, results=results)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
