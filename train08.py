"""Fit Choice on UnifiedQA ARC/OBQA and CommonsenseQA train only."""

from collections import Counter
from pathlib import Path
import hashlib
import json
import sys
import zipfile
import numpy as np
from choice08 import MODEL, WIDTH, features, forward, predict, tokens, weights


def cases(root, split):
    with zipfile.ZipFile(root / "qa2.zip") as z:
        with z.open(f"ARC-OBQA-RegLivEnv-IR10V8/{split}.jsonl") as f:
            for line in f:
                row = json.loads(line)
                source = row["id"].split("_")[0]
                if source in ("ARCCH", "ARCEZ", "OBQA"):
                    yield source, row
    with (root / ("cqtrain" if split == "train" else "cqvalid")).open() as f:
        for line in f:
            yield "CommonsenseQA", json.loads(line)


def examples(root, split):
    for source, row in cases(root, split):
        question = row["question"]["stem"].strip()
        choices = row["question"]["choices"]
        answers = [c["text"].strip() for c in choices]
        labels = [str(c["label"]) for c in choices]
        if not all(answers) or str(row["answerKey"]) not in labels:
            continue
        yield source, question, answers, labels.index(str(row["answerKey"]))


def train(root):
    rng = np.random.default_rng(808)
    data = []
    seen = set()
    counts = Counter()
    for name, q, a, y in examples(root, "train"):
        data.append((features(q, a), y))
        counts[name] += 1
        seen.add(tuple(tokens(q)))
    model = {
        key: rng.normal(0, 0.04, size=shape).astype("f")
        for key, shape in dict(embedding=(WIDTH, 16), hidden=(8, 16), out=16, bias=16).items()
    }
    for lr in (0.035, 0.018, 0.009):
        for i in rng.permutation(len(data)):
            feat, y = data[i]
            x, ids = feat
            h, s = forward(model, feat)
            g = np.exp(s - s.max())
            g /= g.sum()
            g[y] -= 1
            dz = g[:, None] * model["out"] * (1 - h * h)
            model["out"] -= lr * (h.T @ g)
            model["hidden"] -= lr * (x.T @ dz)
            model["bias"] -= lr * dz.sum(0)
            for indices, grad in zip(ids, dz, strict=False):
                np.add.at(model["embedding"], indices, -lr * grad / max(1, len(indices)) ** 0.5)
    np.savez(MODEL, **{k: v.astype("f2") for k, v in model.items()})
    weights.cache_clear()
    scores = {}
    excluded = Counter()
    for name, q, a, y in examples(root, "dev"):
        if tuple(tokens(q)) in seen:
            excluded[name] += 1
            continue
        result = scores.setdefault(name, dict(correct=0, total=0, random_expected=0))
        result["correct"] += int(predict(q, a) == y)
        result["total"] += 1
        result["random_expected"] += 1 / len(a)
    return dict(
        train=counts,
        dev=scores,
        excluded_train_stems=excluded,
        sha256={
            k: hashlib.sha256((root / k).read_bytes()).hexdigest()
            for k in ("qa2.zip", "cqtrain", "cqvalid")
        },
    )


if __name__ == "__main__":
    print(json.dumps(train(Path(sys.argv[1])), indent=2))
