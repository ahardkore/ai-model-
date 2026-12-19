import csv, re, sys
from collections import Counter
import numpy as np
import math67 as m


def restore(row):
    nums = row["Numbers"].split()
    return re.sub(
        r"number(\d+)", lambda x: nums[int(x[1])].removesuffix(".0"), row["Question"]
    )


def train(path):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    parsed = [m.parse(restore(row)) for row in rows]
    count = Counter(w for t, _ in parsed for w in set(t))
    vocab = {w for w, c in count.items() if c >= 35}
    features = [m.features(t, vocab) for t, _ in parsed]
    df = np.zeros(65536, dtype="f")
    for x in features:
        df[list(x)] += 1
    idf = (1 + np.log((len(rows) + 1) / (df + 1))) ** 0.4
    idx = []
    values = []
    starts = []
    for x in features:
        starts.append(len(idx))
        idx.extend(x)
        v = np.sqrt(list(x.values())) * idf[list(x)]
        values.extend(v / np.linalg.norm(v))
    np.savez_compressed(
        m.MODEL,
        idx=np.array(idx, "i"),
        values=np.array(values, "f"),
        starts=starts,
        idf=idf,
        vocab=sorted(vocab),
        sizes=[len(n) for t, n in parsed],
        codes=[row["Equation"] for row in rows],
    )


if __name__ == "__main__":
    train(sys.argv[1])
