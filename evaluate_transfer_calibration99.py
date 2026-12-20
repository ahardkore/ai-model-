"""One-shot full-stack check of a train-partition Select65 selector.

The candidate selector was fitted and its score threshold chosen using a held-out
partition of NQ *training* data only. This evaluator samples previously unused
NQ-Open dev questions and compares the old versus candidate selector without
passing reference answers to Grove. Do not adjust the candidate from this result.
"""
import argparse
import hashlib
import json
import random
import tempfile
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from assistant import Assistant
from lora99 import cases
import select65
import transfer100
from train06 import metrics, normalize

PRIOR = ((812, 100), (202612, 100), (20261220, 300), (20261221, 300), (20261223, 300))


def load_rows(path, train_questions):
    rows, exact = [], 0
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            question, answers = row.get("question", "").strip(), row.get("answer")
            if not question or not isinstance(answers, list) or not answers:
                continue
            if normalize(question) in train_questions:
                exact += 1
                continue
            rows.append({"question": question, "answers": answers})
    return rows, exact


def prior_questions(rows):
    used = set()
    for seed, count in PRIOR[:2]:
        sample = list(rows)
        random.Random(seed).shuffle(sample)
        used.update(row["question"] for row in sample[:count])
    remaining = [row for row in rows if row["question"] not in used]
    for seed, count in PRIOR[2:]:
        random.Random(seed).shuffle(remaining)
        used.update(row["question"] for row in remaining[:count])
        remaining = [row for row in remaining if row["question"] not in used]
    return used


def arm(rows, db, model_path, min_score):
    scores, routes = Counter(), Counter()
    with tempfile.TemporaryDirectory(prefix="transfer-cal-ab-") as folder:
        app = Assistant({"profiles": {"Default": ""}, "index": False,
                         "packs_db": str(db)}, Path(folder) / "chat.db")
        old_model = select65.MODEL
        old_min = transfer100.MIN_SCORE
        select65.MODEL, transfer100.MIN_SCORE = model_path, min_score
        select65.load.cache_clear()
        try:
            for i, row in enumerate(rows):
                route, output = app.ask(row["question"], f"transfer-cal-{i}", "Local tools", "Default")
                prediction = (output or "").splitlines()[0].strip()
                attempted = route != "Guide" and bool(prediction)
                exact = max((metrics(prediction, ref)[0] for ref in row["answers"]), default=0) if attempted else 0
                scores["questions"] += 1
                scores["attempted"] += attempted
                scores["exact"] += exact
                scores["f1"] += max((metrics(prediction, ref)[1] for ref in row["answers"]), default=0) if attempted else 0
                routes[route] += 1
        finally:
            select65.MODEL, transfer100.MIN_SCORE = old_model, old_min
            select65.load.cache_clear()
    n, answered = scores["questions"], scores["attempted"]
    return {
        "questions": n,
        "attempted": answered,
        "coverage": answered / n,
        "exact": scores["exact"],
        "exact_rate_all": scores["exact"] / n,
        "exact_rate_attempted": scores["exact"] / answered if answered else None,
        "mean_token_f1_all": scores["f1"] / n,
        "routes": dict(routes),
    }


def run(source, nq_data, db, candidate_model, count=300, seed=20261223,
        candidate_threshold=1.0):
    source, nq_data, db, candidate_model = map(Path, (source, nq_data, db, candidate_model))
    train_questions = {normalize(q) for q, _ in cases(nq_data, True)}
    rows, exact_train = load_rows(source, train_questions)
    prior = prior_questions(rows)
    rows = [row for row in rows if row["question"] not in prior]
    if not 1 <= count <= len(rows):
        raise ValueError(f"count must be 1..{len(rows)} after exclusions")
    random.Random(seed).shuffle(rows)
    sample = rows[:count]
    baseline = arm(sample, db, select65.MODEL, 0.0)
    candidate = arm(sample, db, candidate_model, candidate_threshold)
    return {
        "dataset": "NQ-Open dev, exact train overlap filtered",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "previous_nq_dev_questions_excluded": len(prior),
        "exact_train_overlaps_excluded": exact_train,
        "sample_seed": seed,
        "sampled": count,
        "candidate_selector_sha256": hashlib.sha256(candidate_model.read_bytes()).hexdigest(),
        "candidate_threshold": candidate_threshold,
        "baseline_current_selector": baseline,
        "candidate_train_partition_selector": candidate,
        "warning": "One-shot diagnostic only. Dev answers were scoring-only; never tune this selector on this sample. NQ may have semantic overlap or pretraining exposure.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--nq-data", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--candidate-model", type=Path, required=True)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--candidate-threshold", type=float, default=1.0)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.nq_data, args.db, args.candidate_model,
                         args.count, args.seed, args.candidate_threshold), indent=2))
