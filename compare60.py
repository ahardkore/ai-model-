from pathlib import Path
from collections import Counter
import sys, json, random, statistics, time
import train06, extract19, mobile20
from benchmark09 import tally


def run(path, count):
    net = mobile20.load()
    rows = list(train06.load(path))
    excluded = {r[2] for r in random.Random(2020).sample(rows, 1000)}
    rows = [r for r in rows if r[2] not in excluded]
    report = Counter()
    times = []
    for _, _, body, q, refs in random.Random(60).sample(rows, count):
        hits = []
        for name, reader in [("old", extract19), ("new", net)]:
            start = time.perf_counter()
            answer = reader.select(body, q)[0]
            if name == "new":
                times.append(time.perf_counter() - start)
            em, f1 = map(max, zip(*(train06.metrics(answer, r["text"]) for r in refs)))
            hits.append(em)
            report[name + "_f1"] += f1
        tally(report, *hits)
    for k in ("old_f1", "new_f1"):
        report[k] /= count
    return dict(
        seed=60, pool=len(rows), median_seconds=statistics.median(times), results=report
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), int(sys.argv[2])), indent=2))
