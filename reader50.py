"""Paired extractive answers with identical reader and shuffled document sets."""

import sys, json
from pathlib import Path
from collections import Counter
from benchmark09 import normalize, tally
import bridge50, compare50, mobile20


def run(path):
    scores = Counter()
    net = mobile20.load()
    for q, docs, gold, answer in compare50.cases(path):
        a, b = (bridge50.select(q, docs, k) for k in (False, True))
        old = bridge50.read(net, q, docs, a)
        new = old if a == b else bridge50.read(net, q, docs, b)
        tally(
            scores,
            normalize(old) == normalize(answer),
            normalize(new) == normalize(answer),
        )
        scores["changed_pairs"] += a != b
        scores["attempts"] += bool(new)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
