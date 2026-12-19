"""Open-set retrieval diagnostic using a fixed half of the v57 candidate pool."""

import json, sys
from pathlib import Path
from collections import Counter
import numpy as np
from compare57 import sample, m, semantic41


def run(path):
    pairs = sample(path)
    texts = [t for _, t in pairs[:250]]
    matrix = np.stack([m.compact(t) for t in texts])
    counts = Counter()
    for gold, (q, _) in enumerate(pairs):
        ids = m.shortlist(q, texts, matrix)
        v = semantic41.embed([q] + [texts[i] for i in ids])
        ranked = m.rerank(q, texts, ids, v)
        for name, i, score in [
            ("compact", ids[0], matrix[ids[0]] @ m.compact(q)),
            ("hybrid", ranked[0], v[1 + list(ids).index(ranked[0])] @ v[0]),
        ]:
            present = gold < len(texts)
            hit = m.matches(q, texts[i], score)
            counts[
                name
                + ("_present" if present else "_absent")
                + ("_returned" if hit else "_declined")
            ] += 1
            if i == gold:
                counts[name + "_first"] += 1
                counts[name + "_correct_returned"] += int(hit)
    return counts


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
