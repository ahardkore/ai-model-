"""Paired GSM8K test sample; no training on evaluation questions."""

from pathlib import Path
from collections import Counter
import random, sys, json, time, statistics, hashlib
import arithmetic12, word07, program10, teacher11
from benchmark09 import tally


def run(path, count=64):
    engine = teacher11.load()
    data = list(word07.records(path))
    scores = Counter()
    times = []
    for i in random.Random(1212).sample(range(len(data)), count):
        q, y = data[i]
        old = program10.predict(q)
        start = time.perf_counter()
        new = arithmetic12.predict(engine, q)
        times.append(time.perf_counter() - start)
        scores["attempts"] += int(bool(new))
        scores["old_attempts"] += int(bool(old))
        tally(scores, bool(old and old[0] == y), bool(new and new[0] == y))
    return dict(
        seed=1212,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        scores=scores,
        median_seconds=statistics.median(times),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
