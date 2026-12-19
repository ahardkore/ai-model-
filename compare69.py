from pathlib import Path
from collections import Counter
import sys, json, numpy as np
import word07, program10, rank69
from benchmark09 import tally


def run(path):
    report = {}
    counts = Counter()
    for q, y in word07.records(path):
        exact = program10.solve(q)
        rows = [] if exact else program10.candidates(q)
        hits = np.array([r[0] == y for r in rows], bool)
        counts["reachable"] += int(bool(exact and exact[0] == y) or hits.any())
        if rows:
            a = rank69.prior(rows)
            b = rank69.scores(q, rows)
            old = bool(hits[a.argmax()])
            counts["top5_old"] += int(hits[np.argsort(-a)[:5]].any())
            counts["top5_tree"] += int(hits[np.argsort(-b)[:5]].any())
        else:
            old = bool(exact and exact[0] == y)
        for w in (0, 0.25, 0.5, 1, 2):
            new = bool(hits[(b + w * a).argmax()]) if rows else old
            tally(report.setdefault(str(w), Counter()), old, new)
    return dict(paired=report, diagnostics=counts)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
