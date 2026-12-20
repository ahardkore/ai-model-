"""One-shot deterministic GSM8K train-only holdout evaluation for the arithmetic index.

The hash-based holdout is separated before conversion or model fitting. No options
are tuned against its labels. Use an external untouched set for final claims.
"""
import argparse
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

import math67
import math68
from train_gsm8k_arith99 import train

FINAL = re.compile(r"####\s*([-+]?\d[\d,]*(?:\.\d+)?)\s*$")


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def is_holdout(question, modulus=5, bucket=0):
    # Stable, data-independent allocation; selection is based only on question text.
    if modulus < 2 or not 0 <= bucket < modulus:
        raise ValueError("require modulus >= 2 and 0 <= bucket < modulus")
    value = int.from_bytes(hashlib.sha256(question.encode("utf-8")).digest()[:4], "big")
    return value % modulus == bucket


def score(rows, predict):
    correct = answered = 0
    for row in rows:
        match = FINAL.search(row["answer"].strip())
        if not match:
            continue
        gold = Fraction(match.group(1).replace(",", ""))
        try:
            result = predict(row["question"])
            value = result[0] if isinstance(result, tuple) else result
            answered += value is not None
            correct += value is not None and Fraction(str(value)) == gold
        except (ValueError, TypeError, ZeroDivisionError, IndexError):
            pass
    return {"n": len(rows), "answered": answered, "exact": correct, "accuracy": correct / len(rows) if rows else None}


def run(source, workdir, modulus=5, bucket=0):
    rows = load_jsonl(source)
    train_rows = [r for r in rows if not is_holdout(r["question"], modulus, bucket)]
    heldout = [r for r in rows if is_holdout(r["question"], modulus, bucket)]
    if not train_rows or not heldout:
        raise ValueError("empty deterministic split")
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    train_path = workdir / "gsm8k_train_partition.jsonl"
    train_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in train_rows) + "\n", encoding="utf-8")
    model = workdir / "gsm8k_arith_holdout.npz"
    report = train(train_path, model)
    legacy_model = math67.MODEL
    try:
        math67.MODEL = model
        math67.load.cache_clear()
        candidate = score(heldout, math67.predict)
    finally:
        math67.MODEL = legacy_model
        math67.load.cache_clear()
    return {
        "dataset": "GSM8K train split only; deterministic question-hash partition",
        "split_rule": f"first 32 bits of SHA-256(question UTF-8) modulo {modulus}; bucket {bucket} held out",
        "source_sha256": hashlib.sha256(Path(source).read_bytes()).hexdigest(),
        "train_partition_records": len(train_rows),
        "heldout_records": len(heldout),
        "heldout_question_answers_read_only_for_final_aggregate_score": True,
        "training": report,
        "current_v68_baseline": score(heldout, math68.predict),
        "candidate": candidate,
        "warning": "Exploratory split of GSM8K training data, not a benchmark test or tuned result.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train_jsonl", type=Path)
    parser.add_argument("workdir", type=Path, help="Temporary directory outside Git")
    parser.add_argument("--modulus", type=int, default=5)
    parser.add_argument("--bucket", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(run(args.train_jsonl, args.workdir, args.modulus, args.bucket), indent=2))
