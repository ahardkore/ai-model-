"""All WebQuestions rows, no eligibility filters. Keep returned sets and strict metrics."""

from pathlib import Path
import json, sys, tempfile, re
from collections import Counter
from unittest.mock import patch
from assistant import Assistant
from benchmark09 import tally
import planner99, train_plan99, geo32


def grade(text, refs, relaxed=False):
    def norm(s):
        key = geo32.key(s)
        return key.removesuffix(" language") if relaxed else key

    predictions = {norm(s) for s in text.partition("\n")[0].split("; ") if norm(s)}
    gold = {norm(s) for s in refs if norm(s)}
    n = len(predictions & gold)
    return (
        bool(gold and predictions == gold),
        2 * n / max(1, len(predictions) + len(gold)),
        bool(n),
    )


def run(folder, split, semantic):
    cases = train_plan99.read(folder, split)
    stats = Counter()
    changes = Counter()
    goals = Counter()
    correct = Counter()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        planner = planner99.answer
        for i, r in enumerate(cases):
            q = r["qText"]
            refs = r["answers"]
            with patch("planner99.answer", return_value=None):
                _, base = app.ask(q, "base" + str(i), "Local tools", "Default")
            with patch(
                "planner99.answer", side_effect=lambda text: planner(text, semantic)
            ):
                route, answer = app.ask(q, "plan" + str(i), "Local tools", "Default")
            a, f, _ = grade(base, refs)
            b, g, _ = grade(answer, refs)
            tally(changes, a, b)
            stats["old_set_f1_sum"] += f
            stats["new_set_f1_sum"] += g
            if route == "Semantic planner":
                goal = answer.split("Inferred relation: ")[-1]
                goals[goal] += 1
                exact, f1, overlap = grade(answer, refs, True)
                correct[goal] += overlap
                stats["planned"] += 1
                stats["relaxed_exact"] += exact
                stats["relaxed_f1_sum"] += f1
                stats["relaxed_overlap"] += overlap
    return dict(
        split=split,
        semantic=semantic,
        exact_sets=changes,
        stats=stats,
        goals=goals,
        relaxed_overlap_by_goal=correct,
    )


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), sys.argv[2], sys.argv[3] == "both"), indent=2)
    )
