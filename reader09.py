"""Train semantic span weights on SQuAD train only, in memory-bounded rounds."""

import json, random, sys
from pathlib import Path
import numpy as np
import train06, extract09


def train(path):
    rows = list(train06.load(path))
    random.Random(909).shuffle(rows)
    model = None
    total = 0
    for chunk in range(4):
        samples = []
        for _, _, text, q, refs in rows[chunk * 6000 : (chunk + 1) * 6000]:
            spans, x = extract09.encode(text, q)
            start = refs[0]["answer_start"]
            end = start + len(refs[0]["text"])
            indices = [i for i, (a, b) in enumerate(spans) if a < end and b > start]
            if indices:
                samples.append((x, indices[0], indices[-1]))
        total += len(samples)
        model = train06.optimize(
            samples, model, 4, [0.006, 0.003, 0.002, 0.001][chunk], 909 + chunk
        )
        print("rows", total, flush=True)
    np.savez_compressed(extract09.MODEL, hidden=model[0], heads=model[1])


if __name__ == "__main__":
    train(Path(sys.argv[1]))
