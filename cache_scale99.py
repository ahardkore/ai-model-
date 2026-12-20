import sys, json, time
from pathlib import Path
from collections import Counter
import rank_scale99 as rank, scale99, train_plan99


def run(folder, split, out):
    stats = Counter()
    start = time.monotonic()
    with scale99.connect() as db, out.open("w") as f:
        for r in train_plan99.read(folder, split):
            stats["total"] += 1
            hit = rank.candidates(db, r["qText"])
            if hit:
                stats[hit[1]] += 1
                stats["reader"] += hit[2][-1].rel == "excerpt"
                print(json.dumps([r["qId"], *hit]), file=f)
    print(dict(stats), round(time.monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
