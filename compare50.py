import json, random, sys, hashlib
from pathlib import Path
from collections import Counter
from benchmark09 import tally
import bridge50


def cases(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "fe8f91b59c818792e404e0d4d110c5eb28d8b7de04bbf37694bdafa2d5025163"
    ):
        raise ValueError("Dataset mismatch")
    rng = random.Random(50)
    for row in json.loads(path.read_bytes()):
        docs = [(row["title_" + k], " ".join(row["para_" + k])) for k in "ab"] + [
            (t, " ".join(b)) for t, b, _ in row["distractors"]
        ]
        order = list(range(len(docs)))
        rng.shuffle(order)
        yield row["question"], [docs[i] for i in order], {
            order.index(0),
            order.index(1),
        }, row["answer"]


def run(path):
    scores = Counter()
    for q, docs, gold, _ in cases(path):
        a = set(bridge50.select(q, docs, False))
        b = set(bridge50.select(q, docs))
        tally(scores, a == gold, b == gold)
        scores["old_supports"] += len(a & gold)
        scores["new_supports"] += len(b & gold)
        scores["documents"] += len(docs)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
