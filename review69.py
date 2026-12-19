import sys, json
from collections import Counter
from pathlib import Path
import steps69, word07, program10


def run(path):
    scores = Counter()
    for q, y in word07.records(path):
        exact = program10.solve(q)
        old = [exact[0]] if exact else []
        if not exact:
            rows = program10.candidates(q)
            if rows:
                for i in (-steps69.rank69.prior(rows)).argsort(kind="stable"):
                    if rows[i][0] not in old:
                        old.append(rows[i][0])
        new = [v for v, _ in steps69.choices(q)]
        scores["total"] += 1
        for name, values in [("old", old), ("new", new)]:
            for k in (1, 3, 5, 10):
                scores[name + str(k)] += y in values[:k]
            scores[name + "_pool"] += y in values
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
