import random, sys, json, time, statistics
from pathlib import Path
from collections import Counter
import teacher11, answers13, train06, extract10, packs08
from benchmark09 import normalize, tally


def run(mode, path, n, seed):
    rng = random.Random(seed)
    net = teacher11.load()
    scores = Counter()
    times = []
    with packs08.connect(packs08.DEFAULT) as db:
        if mode == "reading":
            data = list(train06.load(path))
        elif mode == "fact":
            data = []
            seen = set()
            for line in path.read_text().splitlines()[1000:]:
                row = json.loads(line)
                q = row["question"]
                key = packs08.norm(q)
                if key not in seen and not packs08.exact(db, q, pack="nq"):
                    data.append(row)
                seen.add(key)
        else:
            raise ValueError(mode)
        for item in rng.sample(data, n):
            start = time.perf_counter()
            if mode == "reading":
                _, _, body, q, refs = item
                pred = answers13.extract(net, body, q)
                times.append(time.perf_counter() - start)
                old = extract10.select(body, q)[0]

                def hit(s):
                    return any(train06.metrics(s, r["text"])[0] for r in refs)

            else:
                q = item["question"]
                pred, rows = answers13.fact(net, db, q)
                times.append(time.perf_counter() - start)
                old = rows[0]["value"] if rows else ""

                def hit(s):
                    return normalize(s) in set(map(normalize, item["answer"]))

            tally(scores, hit(old), hit(pred))
    return dict(
        mode=mode,
        seed=seed,
        pool=len(data),
        scores=scores,
        median_seconds=statistics.median(times),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])),
            indent=2,
        )
    )
