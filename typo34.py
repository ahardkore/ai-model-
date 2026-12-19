"""One internal adjacent character transposition per eligible utterance."""

import random, re, json, sys, hashlib
from pathlib import Path
from collections import Counter
from train27 import SHA
from benchmark09 import tally
import intent34 as m


def typo(q, rng):
    positions = [
        i
        for match in re.finditer("[a-zA-Z]{4,}", q)
        for i in range(match.start() + 1, match.end() - 2)
        if q[i] != q[i + 1]
    ]
    if positions:
        i = rng.choice(positions)
        return q[:i] + q[i + 1] + q[i] + q[i + 2 :]


def run(path, predict=m.predict):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Dataset mismatch")
    d = json.loads(path.read_bytes())
    rng = random.Random(34)
    seen = {tuple(m.base.words(q)) for q, _ in d["train"] + d["val"]}
    report = Counter()
    for q, t in d["test"]:
        key = tuple(m.base.words(q))
        if key in seen:
            continue
        seen.add(key)
        s = typo(q, rng)
        if s:
            tally(report, m.base.predict(s) == t, predict(s) == t)
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
