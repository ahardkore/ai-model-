"""Replicate the seeded v0.9 Qwen comparison, and score two-support reading separately."""

from collections import Counter
from pathlib import Path
import random, json, sys, time, statistics
import choice08, choice10, extract10, teacher11
from train08 import examples
from benchmark09 import normalize, tally


def run(root, mode):
    net = teacher11.load()
    scores = {}
    times = []
    if mode == "choice":
        seen = {tuple(choice08.tokens(q)) for _, q, _, _ in examples(root, "train")}
        groups = {}
        for name, q, a, y in examples(root, "dev"):
            if tuple(choice08.tokens(q)) not in seen:
                groups.setdefault(name, []).append((q, a, y))
        rng = random.Random(909)
        for name, rows in groups.items():
            for q, a, y in rng.sample(rows, 25):
                start = time.perf_counter()
                pred = int(teacher11.logits(net, q, a).argmax())
                times.append(time.perf_counter() - start)
                tally(
                    scores.setdefault(name, Counter()),
                    choice10.predict(q, a) == y,
                    pred == y,
                )
    elif mode == "reading":
        for item in json.loads((root / "hotdev").read_text()):
            a, b = [" ".join(item["para_" + k]) for k in "ab"]
            q = item["question"]
            y = normalize(item["answer"])
            start = time.perf_counter()
            pred = teacher11.synthesize(net, q, [a, b])
            times.append(time.perf_counter() - start)
            old = extract10.select(a + " " + b, q)[0]
            tally(
                scores.setdefault("supports", Counter()),
                normalize(old) == y,
                normalize(pred) == y,
            )
    else:
        raise ValueError(mode)
    print(
        json.dumps(
            dict(scores=scores, median_seconds=statistics.median(times)), indent=2
        )
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
