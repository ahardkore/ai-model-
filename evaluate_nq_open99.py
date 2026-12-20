"""Evaluate Grove's Local tools route on a fixed NQ-Open dev sample.

This is a benchmark-only evaluator. It never passes reference answers into Grove
and excludes exact normalized questions present in the configured NQ train pack.
"""

import argparse
import hashlib
import json
import random
import tempfile
from collections import Counter
from pathlib import Path

from assistant import Assistant
from lora99 import cases
from train06 import metrics, normalize


def load(path, nq_train):
    rows, excluded = [], 0
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            question = row.get("question", "").strip()
            answers = row.get("answer")
            if not question or not isinstance(answers, list) or not answers:
                continue
            if normalize(question) in nq_train:
                excluded += 1
                continue
            rows.append({"question": question, "answers": answers})
    return rows, excluded


def run(source, nq_data, db="preview-packs.db", count=100, seed=812,
        model="Local tools", profile="Default"):
    source, nq_data = Path(source), Path(nq_data)
    train_questions = {normalize(q) for q, _ in cases(nq_data, True)}
    rows, excluded = load(source, train_questions)
    if count < 1 or count > len(rows):
        raise ValueError(f"count must be 1..{len(rows)} after exact train overlap filtering")
    random.Random(seed).shuffle(rows)
    rows = rows[:count]
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    overall, routes = Counter(), Counter()
    by_route = {}
    with tempfile.TemporaryDirectory() as folder:
        app = Assistant(
            {"profiles": {profile: ""}, "index": False, "packs_db": str(db)},
            Path(folder) / "chat.db",
        )
        for i, row in enumerate(rows):
            route, output = app.ask(row["question"], f"nq-open-{i}", model, profile)
            prediction = (output or "").splitlines()[0].strip()
            attempted = route != "Guide" and bool(prediction)
            scores = [metrics(prediction, ref) for ref in row["answers"]]
            exact = max((score[0] for score in scores), default=0) if attempted else 0
            f1 = max((score[1] for score in scores), default=0) if attempted else 0
            overall["questions"] += 1
            overall["attempted"] += attempted
            overall["exact"] += exact
            overall["f1"] += f1
            routes[route] += 1
            stats = by_route.setdefault(route, Counter())
            stats["questions"] += 1
            stats["attempted"] += attempted
            stats["exact"] += exact
            stats["f1"] += f1
    route_metrics = {}
    for route, stats in by_route.items():
        n = stats["questions"]
        attempted = stats["attempted"]
        route_metrics[route] = {
            "questions": n,
            "attempted": attempted,
            "coverage": round(attempted / n, 4),
            "exact_matches": stats["exact"],
            "exact_rate_all": round(stats["exact"] / n, 4),
            "exact_rate_attempted": round(stats["exact"] / attempted, 4)
            if attempted else None,
            "mean_token_f1_all": round(stats["f1"] / n, 4),
        }
    return {
        "dataset": "NQ-Open original dev",
        "source_sha256": digest,
        "sample_seed": seed,
        "exact_normalized_train_question_overlaps_excluded": excluded,
        "sampled": count,
        "metrics": {
            "questions": overall["questions"],
            "attempted": overall["attempted"],
            "coverage": round(overall["attempted"] / count, 4),
            "exact_matches": overall["exact"],
            "exact_match_rate_all": round(overall["exact"] / count, 4),
            "exact_match_rate_attempted": round(overall["exact"] / overall["attempted"], 4)
            if overall["attempted"] else None,
            "mean_token_f1_all": round(overall["f1"] / count, 4),
        },
        "routes": dict(routes),
        "route_metrics": route_metrics,
        "note": "Diagnostic sample, not a broad accuracy estimate. NQ-Open is CC BY-SA 3.0. Exact train-question overlaps are excluded, but paraphrase/model pretraining leakage may remain. References are evaluation-only and never sent to Grove.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="NQ-open.dev.jsonl")
    parser.add_argument("--nq-data", type=Path, required=True, help="NQ train pack folder")
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=812)
    parser.add_argument("--model", default="Local tools")
    parser.add_argument("--profile", default="Default")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.nq_data, args.db, args.count, args.seed,
                         args.model, args.profile), indent=2, ensure_ascii=False))
