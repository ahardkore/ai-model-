"""Build a Grove arithmetic-retrieval model from GSM8K train examples only.

The caller supplies the train.jsonl path and an external output path. This script
has no test/validation-data argument; keep all evaluation splits out of training.
"""

import argparse
import hashlib
import json
from pathlib import Path
import math67
import train67
from convert_gsm8k_to_arith99 import convert


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def train(source, destination):
    source, destination = Path(source), Path(destination)
    if source.name not in {"train.jsonl", "gsm8k_train_partition.jsonl"}:
        raise ValueError("Refusing non-training split; provide train.jsonl or a train-only partition")
    destination.parent.mkdir(parents=True, exist_ok=True)
    import tempfile

    with tempfile.TemporaryDirectory(prefix="grove-gsm8k-") as folder:
        table = Path(folder) / "train.csv"
        stats = convert(source, table)
        if stats.get("converted", 0) < 100:
            raise ValueError(f"Too few supported GSM8K training rows: {stats}")
        original = math67.MODEL
        try:
            math67.MODEL = destination
            train67.train(table)
        finally:
            math67.MODEL = original
    report = {
        "dataset": "GSM8K train split",
        "source": "https://github.com/openai/grade-school-math",
        "source_sha256": sha256(source),
        "converted_rows": stats["converted"],
        "skipped_rows": stats["skipped"],
        "model": destination.name,
        "model_sha256": sha256(destination),
        "attribution": "GSM8K by OpenAI; https://github.com/openai/grade-school-math",
        "evaluation_data_used_for_training": False,
    }
    destination.with_suffix(destination.suffix + ".run.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train_jsonl", type=Path, help="GSM8K train.jsonl only")
    parser.add_argument("output_model", type=Path, help="Model destination outside Git")
    args = parser.parse_args()
    print(json.dumps(train(args.train_jsonl, args.output_model), indent=2))
