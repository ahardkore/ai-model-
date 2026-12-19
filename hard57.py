"""Compare a known duplicate to a labeled nonduplicate for the same query."""

import csv, sys, json, random
from pathlib import Path
from collections import Counter
import numpy as np
from compare57 import sample, semantic41, m, tally


def run(path):
    pairs = dict(sample(path))
    neg = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["is_duplicate"] != "0":
                continue
            a, b = row["question1"], row["question2"]
            for q, t in ((a, b), (b, a)):
                if q in pairs and t not in (q, pairs[q]):
                    neg.setdefault(q, t)
    rng = random.Random(57)
    scores = Counter()
    for q, t in neg.items():
        texts = [pairs[q], t]
        rng.shuffle(texts)
        gold = texts.index(pairs[q])
        ids = m.shortlist(q, texts, np.stack([m.compact(x) for x in texts]))
        new = m.rerank(q, texts, ids, semantic41.embed([q] + [texts[j] for j in ids]))
        tally(scores, ids[0] == gold, new[0] == gold)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
