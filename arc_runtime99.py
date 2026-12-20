"""ARC with identical four-choice inputs, FP32 compute, two weight formats."""

import sys, json, random, zipfile, hashlib
from pathlib import Path
from collections import Counter
import numpy as np
from tokenizers import Tokenizer
import precision99, numpy99, qwen09
from benchmark09 import tally


def sample(file, count):
    precision99.verify(
        file,
        json.loads(Path("releases/v0.8/sources.json").read_text())["qa2.zip"]["sha256"],
    )
    rng = random.Random(99)
    groups = {"ARCCH": [], "ARCEZ": []}
    with zipfile.ZipFile(file) as z, z.open(
        "ARC-OBQA-RegLivEnv-IR10V8/test.jsonl"
    ) as f:
        for line in f:
            row = json.loads(line)
            name = row["id"].split("_")[0]
            if name not in groups:
                continue
            choices = row["question"]["choices"]
            labels = [str(c["label"]) for c in choices]
            answers = [c["text"].strip() for c in choices]
            if (
                len(set(answers)) != 4
                or len(labels) != 4
                or str(row["answerKey"]) not in labels
            ):
                continue
            groups[name].append(
                (
                    row["question"]["stem"].strip(),
                    answers,
                    labels.index(str(row["answerKey"])),
                )
            )
    for name, rows in groups.items():
        yield name, rng.sample(rows, count)


def run(file, folder, count):
    weights = precision99.weights(folder / "model.safetensors")
    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    labels = [tok.token_to_id(c) for c in "ABCD"]
    result = {}
    for name, rows in sample(file, count):
        batch = [
            tok.encode(qwen09.question_prompt(q, order), add_special_tokens=False).ids
            for q, opts, _ in rows
            for order in (opts, opts[::-1])
        ]

        def predict(provider):
            scores = numpy99.forward(qwen09.QWEN, batch, provider)[:, labels].reshape(
                count, 2, 4
            )
            a = scores[:, 0]
            b = scores[:, 1, ::-1]
            return a.argmax(1), b.argmax(1), (a + b).argmax(1)

        low, high = predict(None), predict(weights)
        stats = result[name] = {}
        for key, x, y in zip(("forward", "reverse", "paired"), low, high):
            c = stats[key] = Counter()
            for i, j, (_, _, ref) in zip(x, y, rows):
                tally(c, i == ref, j == ref)
        stats["changed"] = [int((v[0] != v[1]).sum()) for v in (low, high)]
    return result


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), indent=2
        )
    )
