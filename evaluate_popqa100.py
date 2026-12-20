"""Evaluate Grove's entity-fact coverage on an external PopQA TSV (never train on it).

Source: AlexTMallen/adaptive-retrieval/data/popQA.tsv. The caller supplies a local
copy; this repository deliberately does not bundle the benchmark records.
"""
import argparse
import csv
import hashlib
import json
import random
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from assistant import Assistant
from lora99 import cases
from train06 import normalize


def contains_alias(prediction, aliases):
    text = " " + normalize(prediction) + " "
    return any((alias := normalize(a)) and (" " + alias + " ") in text for a in aliases)


def usable_answer(route, output):
    """Ignore instructions/clarifications so their incidental alias words are not scored."""
    first = (output or "").splitlines()[0].strip()
    if not first or route == "Guide":
        return False
    if first.casefold().startswith(("which city?", "try ", "use ", "select ")):
        return False
    return True


def load(path, nq_train):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    rows, excluded = [], 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            question = row.get("question", "").strip()
            if not question or normalize(question) in nq_train:
                excluded += bool(question)
                continue
            aliases = json.loads(row.get("possible_answers") or "[]")
            if not isinstance(aliases, list) or not aliases:
                continue
            row["question"], row["aliases"] = question, aliases
            rows.append(row)
    return rows, excluded, digest


def run(source, db, nq_data, count=500, seed=12018, model="Local tools", profile="Default"):
    source, nq_data = Path(source), Path(nq_data)
    nq_train = {normalize(q) for q, _ in cases(nq_data, True)}
    rows, excluded, digest = load(source, nq_train)
    if count < 1 or count > len(rows):
        raise ValueError(f"count must be 1..{len(rows)} after exact NQ train-question filtering")
    random.Random(seed).shuffle(rows)
    rows = rows[:count]
    overall, routes = Counter(), Counter()
    relations = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as folder:
        app = Assistant(
            {"profiles": {profile: ""}, "index": False, "packs_db": str(db)},
            Path(folder) / "chat.db",
        )
        for i, row in enumerate(rows):
            route, output = app.ask(row["question"], f"popqa-{i}", model, profile)
            answer = normalize((output or "").splitlines()[0])
            attempted = usable_answer(route, output)
            correct = attempted and contains_alias(answer, row["aliases"])
            overall["questions"] += 1
            overall["attempted"] += attempted
            overall["correct"] += correct
            routes[route] += 1
            bucket = relations[row.get("prop", "unknown")]
            bucket["questions"] += 1
            bucket["attempted"] += attempted
            bucket["correct"] += correct
    return {
        "dataset": "PopQA",
        "source_sha256": digest,
        "sample_seed": seed,
        "exact_normalized_NQ_training_questions_excluded": excluded,
        "sampled": count,
        "metrics": {
            **dict(overall),
            "coverage": round(overall["attempted"] / count, 4),
            "accuracy_all": round(overall["correct"] / count, 4),
            "accuracy_attempted": round(overall["correct"] / overall["attempted"], 4)
            if overall["attempted"] else None,
        },
        "routes": dict(routes),
        "top_relations": {
            k: dict(v) for k, v in sorted(relations.items(), key=lambda item: -item[1]["questions"])[:15]
        },
        "note": "Development diagnostic only: PopQA is an entity-centric benchmark, exact NQ overlap removed, near duplicates may remain. Never use sampled test questions or answers for training/tuning and do not compare across different Grove data/model states.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Upstream popQA.tsv (not bundled)")
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--nq-data", type=Path, required=True, help="Directory containing checksum-verified nqtrain from fetch08.py")
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--seed", type=int, default=12018)
    parser.add_argument("--model", default="Local tools")
    parser.add_argument("--profile", default="Default")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.db, args.nq_data, args.count, args.seed, args.model, args.profile), indent=2))
