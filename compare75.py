from pathlib import Path
from collections import Counter
import sys, json
from benchmark09 import tally
import compare50, pair75


def run(path):
    scores = Counter()
    for q, docs, gold, _ in compare50.cases(path):
        old = set(pair75.m.select(q, docs))
        rows = pair75.features(q, docs)
        new = set(pair75.pick(rows))
        tally(scores, old == gold, new == gold)
        scores["old_docs"] += len(old & gold)
        scores["new_docs"] += len(new & gold)
        scores["available"] += any(set(row[:2]) == gold for row in rows)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
