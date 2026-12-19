"""Compare both readers over all SQuAD 1.1 development questions and Hotpot sample."""

import json, hashlib, sys, random
from collections import Counter
from pathlib import Path
from time import perf_counter
from statistics import median
import extract09, extract10, train06
from benchmark09 import tally, normalize


def run(dev, hot):
    ids = {row["id"] for row in json.loads(Path("releases/v0.6/initial.json").read_text())}
    data = list(train06.load(dev))
    known = {r[2] for r in data if r[1] in ids}
    seen = set()
    random.Random(909).shuffle(data)
    report = {k: Counter() for k in ("prior1000", "prior3393", "remaining", "all", "hotpot")}
    times = {"old": [], "new": []}
    for _, key, body, q, refs in data:
        if key in ids:
            group = "prior1000"
        elif body not in known and normalize(q) not in seen and report["prior3393"]["total"] < 3393:
            group = "prior3393"
        else:
            group = "remaining"
        if group != "remaining":
            seen.add(normalize(q))
        hits = []
        for name, model in [("old", extract09), ("new", extract10)]:
            start = perf_counter()
            prediction = model.select(body, q)[0]
            times[name].append((perf_counter() - start) * 1000)
            em, f1 = map(max, zip(*(train06.metrics(prediction, r["text"]) for r in refs)))
            hits.append(em)
            for k in (group, "all"):
                report[k][name + "_f1"] += f1
        for k in (group, "all"):
            tally(report[k], *hits)
    for k in ("prior1000", "prior3393", "remaining", "all"):
        for name in times:
            report[k][name + "_f1"] /= report[k]["total"]
    for item in json.loads(hot.read_text()):
        body = " ".join(item["para_a"] + item["para_b"])
        tally(
            report["hotpot"],
            *(
                normalize(model.select(body, item["question"])[0]) == normalize(item["answer"])
                for model in (extract09, extract10)
            )
        )
    report["median_ms"] = {k: median(t) for k, t in times.items()}
    report["sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (dev, hot, extract10.MODEL)
    }
    return report


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
