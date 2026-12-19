"""Balanced, matched development slice. Constrain next-token choice to labels."""

from collections import Counter
import json, random, sys, time
from pathlib import Path
import numpy as np
import choice08, choice09, qwen09
from train08 import examples


def run(root, count):
    seen = {tuple(choice08.tokens(q)) for _, q, _, _ in examples(root, "train")}
    groups = {}
    for name, q, a, y in examples(root, "dev"):
        if tuple(choice08.tokens(q)) not in seen:
            groups.setdefault(name, []).append((q, a, y))
    rng = random.Random(909)
    model = qwen09.load()
    scores = {}
    times = []
    for name, items in groups.items():
        result = Counter()
        for q, a, y in rng.sample(items, count):
            start = time.perf_counter()
            pred = qwen09.predict(model, q, a)
            times.append(time.perf_counter() - start)
            result["qwen"] += int(pred == y)
            result["old"] += int(choice08.predict(q, a) == y)
            result["new"] += int(choice09.scores(choice09.features(q, a)).argmax() == y)
            result["total"] += 1
        scores[name] = result
    print(
        json.dumps(dict(seed=909, median_seconds=float(np.median(times)), scores=scores), indent=2)
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]))
