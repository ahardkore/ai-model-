"""One-shot paired PopQA evaluation for the optional exact fact-index routes.

Uses only a previously unscored deterministic sample. Answer aliases are scored
post hoc and never passed to Grove. This is entity-centric and may be pretraining-
exposed; it is not a general-knowledge accuracy estimate or a tuning harness.
"""
import argparse
import csv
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
from train06 import normalize

PRIOR_SEED, PRIOR_COUNT = 12018, 500


def contains_alias(prediction, aliases):
    text = " " + normalize(prediction) + " "
    return any((alias := normalize(a)) and (" " + alias + " ") in text for a in aliases)


def load(path, nq_train):
    rows, excluded = [], 0
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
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
    return rows, excluded


def arm(rows, db, disable_new_facts):
    totals, routes, route_correct = Counter(), Counter(), Counter()
    per_question = []
    with tempfile.TemporaryDirectory(prefix="popqa-facts-ab-") as folder:
        app = Assistant({"profiles": {"Default": ""}, "index": False,
                         "packs_db": str(db)}, Path(folder) / "chat.db")
        with ExitStack() as stack:
            if disable_new_facts:
                for name in ("_moviefacts_answer", "_kgconv_answer", "_infobox_answer"):
                    stack.enter_context(patch(f"assistant.{name}", return_value=None))
            for i, row in enumerate(rows):
                route, output = app.ask(row["question"], f"popqa-facts-{i}", "Local tools", "Default")
                first = (output or "").splitlines()[0].strip()
                usable = bool(first) and route != "Guide" and not first.casefold().startswith(
                    ("which city?", "try ", "use ", "select ")
                )
                hit = usable and contains_alias(first, row["aliases"])
                totals["questions"] += 1
                totals["attempted"] += usable
                totals["correct"] += hit
                routes[route] += 1
                route_correct[route] += hit
                per_question.append(bool(hit))
    n, attempted = totals["questions"], totals["attempted"]
    summary = {
        "questions": n,
        "attempted": attempted,
        "coverage": attempted / n,
        "correct": totals["correct"],
        "accuracy_all": totals["correct"] / n,
        "accuracy_attempted": totals["correct"] / attempted if attempted else None,
        "routes": {route: {"questions": count, "exact": route_correct[route]}
                   for route, count in routes.items()},
    }
    return summary, per_question


def run(source, db, nq_data, count=300, seed=20261222):
    source, db, nq_data = Path(source), Path(db), Path(nq_data)
    nq_train = {normalize(q) for q, _ in cases(nq_data, True)}
    rows, exact_excluded = load(source, nq_train)
    prior = list(rows)
    random.Random(PRIOR_SEED).shuffle(prior)
    prior_questions = {r["question"] for r in prior[:PRIOR_COUNT]}
    candidates = [r for r in rows if r["question"] not in prior_questions]
    if count < 1 or count > len(candidates):
        raise ValueError(f"count must be 1..{len(candidates)} after prior-sample exclusion")
    random.Random(seed).shuffle(candidates)
    sample = candidates[:count]
    baseline, old_correct = arm(sample, db, True)
    treatment, new_correct = arm(sample, db, False)
    paired = {
        "candidate_correct_baseline_wrong": sum(n and not o for o, n in zip(old_correct, new_correct)),
        "baseline_correct_candidate_wrong": sum(o and not n for o, n in zip(old_correct, new_correct)),
        "both_correct": sum(o and n for o, n in zip(old_correct, new_correct)),
        "both_wrong": sum(not o and not n for o, n in zip(old_correct, new_correct)),
    }
    return {
        "dataset": "PopQA; entity-centric diagnostic only",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "previous_seed_12018_sample_questions_excluded": len(prior_questions),
        "exact_normalized_NQ_train_questions_excluded": exact_excluded,
        "sample_seed": seed,
        "sampled": count,
        "comparison": "paired current stack with versus without Movie/Wikidata/infobox exact fact routes",
        "baseline_without_new_fact_routes": baseline,
        "production_with_new_fact_routes": treatment,
        "paired_exact_outcomes": paired,
        "warning": "Answers were scored once post hoc and not used for training, route design, or thresholds. PopQA may be pretraining-exposed; findings are not general QA accuracy.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--db", type=Path, default=Path("preview-packs.db"))
    parser.add_argument("--nq-data", type=Path, required=True)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261222)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.db, args.nq_data, args.count, args.seed), indent=2))
