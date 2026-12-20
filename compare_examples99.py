from pathlib import Path
import time, json, sys
from collections import Counter
from compare89 import cases, PROFILE, normalize, tally
import teacher11, examples99


def run(path, start, count):
    rows = cases(path)[start : start + count]
    assert len(rows) == count
    assert not {normalize(q) for q, a in rows}.intersection(
        normalize(q) for q, a in examples99.EXAMPLES
    )
    engine = teacher11.load()
    scores = []
    times = []
    try:
        for mode in [False, True]:
            engine.reset()
            clock = time.monotonic()
            values = []
            for q, a in rows:
                prompt = [
                    dict(role="system", content=PROFILE),
                    dict(role="user", content=q),
                ]
                if mode:
                    prompt = examples99.augment(prompt)
                p = normalize(teacher11.complete(engine, prompt, limit=32))
                r = normalize(a)
                values.append((p == r, f" {r} " in f" {p} "))
            scores.append(values)
            times.append(round(time.monotonic() - clock, 2))
    finally:
        engine.close()
    results = dict(start=start, seconds=times)
    for i, key in enumerate(["exact", "contains"]):
        stats = results[key] = Counter()
        for a, b in zip(*scores):
            tally(stats, a[i], b[i])
    return results


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
