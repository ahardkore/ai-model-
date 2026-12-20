"""Paired one-shot evaluation of the optional local fact indexes on fresh NQ dev items.

The baseline suppresses only the movie, KGConv and infobox additions. Existing
Grove routes remain enabled in both arms. Answers are never passed to the model;
only aggregate exact/F1 scores are emitted. This is an evaluation harness, not a
tuning loop, and the selected examples must remain held out from development.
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
from train06 import metrics, normalize

PRIOR_SAMPLES = ((812, 100), (202612, 100), (20261220, 300))


def read_rows(path, nq_train):
    rows, exact_overlap = [], 0
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            q, answers = row.get("question", "").strip(), row.get("answer")
            if not q or not isinstance(answers, list) or not answers:
                continue
            if normalize(q) in nq_train:
                exact_overlap += 1
                continue
            rows.append({"question": q, "answers": answers})
    return rows, exact_overlap


def prior_questions(rows):
    prior = set()
    for seed, count in PRIOR_SAMPLES[:2]:
        sample = list(rows)
        random.Random(seed).shuffle(sample)
        prior.update(row["question"] for row in sample[:count])
    remaining = [row for row in rows if row["question"] not in prior]
    random.Random(PRIOR_SAMPLES[2][0]).shuffle(remaining)
    prior.update(row["question"] for row in remaining[:PRIOR_SAMPLES[2][1]])
    return prior


def run_arm(rows, db, model, profile, disable_new_facts):
    totals = Counter()
    routes = Counter()
    with tempfile.TemporaryDirectory(prefix="nq-facts-ab-") as folder:
        app = Assistant(
            {"profiles": {profile: ""}, "index": False, "packs_db": str(db)},
            Path(folder) / "chat.db",
        )
        with ExitStack() as stack:
            if disable_new_facts:
                for name in ("_moviefacts_answer", "_kgconv_answer", "_infobox_answer"):
                    stack.enter_context(patch(f"assistant.{name}", return_value=None))
            for i, row in enumerate(rows):
                route, output = app.ask(row["question"], f"nq-fact-ab-{i}", model, profile)
                first = (output or "").splitlines()[0].strip()
                attempted = route != "Guide" and bool(first)
                scores = [metrics(first, ref) for ref in row["answers"]]
                totals["questions"] += 1
                totals["attempted"] += attempted
                totals["exact"] += max((s[0] for s in scores), default=0) if attempted else 0
                totals["f1"] += max((s[1] for s in scores), default=0) if attempted else 0
                routes[route] += 1
    n = totals["questions"]
    a = totals["attempted"]
    return {
        "questions": n,
        "attempted": a,
        "coverage": a / n,
        "exact": totals["exact"],
        "exact_rate_all": totals["exact"] / n,
        "exact_rate_attempted": totals["exact"] / a if a else None,
        "mean_token_f1_all": totals["f1"] / n,
        "routes": dict(routes),
    }


def run(source, nq_data, db="preview-packs.db", count=300, seed=20261220,
        model="Local tools", profile="Default"):
    source, nq_data, db = Path(source), Path(nq_data), Path(db)
    train_questions = {normalize(q) for q, _ in cases(nq_data, True)}
    rows, exact_overlap = read_rows(source, train_questions)
    prior = prior_questions(rows)
    candidates = [row for row in rows if row["question"] not in prior]
    if count < 1 or count > len(candidates):
        raise ValueError(f"count must be 1..{len(candidates)} after train/prior-sample exclusions")
    random.Random(seed).shuffle(candidates)
    sample = candidates[:count]
    baseline = run_arm(sample, db, model, profile, disable_new_facts=True)
    treatment = run_arm(sample, db, model, profile, disable_new_facts=False)
    return {
        "dataset": "NQ-Open original dev; evaluation only",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "sample_seed": seed,
        "sampled": count,
        "exact_normalized_train_question_overlaps_excluded": exact_overlap,
        "questions_from_prior_evaluation_samples_excluded": len(prior),
        "comparison": "same questions, production stack with versus without movie/KGConv/infobox routes",
        "baseline_without_new_fact_routes": baseline,
        "production_with_new_fact_routes": treatment,
        "warning": "Single small dev-sample diagnostic; exact train overlap is filtered, but paraphrase and pretraining leakage remain possible. Do not tune on these labels.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--nq-data", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261220)
    parser.add_argument("--model", default="Local tools")
    parser.add_argument("--profile", default="Default")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.nq_data, args.db, args.count, args.seed,
                         args.model, args.profile), indent=2, ensure_ascii=False))
