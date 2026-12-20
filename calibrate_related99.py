from pathlib import Path
import sys, json
from collections import Counter
import compare_lora99, packs08, related99


def run(folder, start, count):
    cases = compare_lora99.sample(folder, start, count)
    results = Counter(total=count)
    with packs08.connect(":memory:") as db:
        packs08.install(db, "nq")
        for q, refs in cases:
            hit = related99.lookup(db, q)
            if not hit:
                continue
            exact, contains, f = compare_lora99.grade(hit[1], refs)
            for threshold in (-100, -2, -1, 0, 1, 2, 3, 4):
                if hit[2] >= threshold:
                    results[str(threshold) + "_returned"] += 1
                    results[str(threshold) + "_exact"] += exact
    return dict(start=start, results=results)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
