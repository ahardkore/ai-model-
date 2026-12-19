"""Independent reference, question transfer, and native memorization checks."""

import hashlib
import json
from pathlib import Path
import re
from statistics import median
import sys
from time import perf_counter
from lab import evaluate
from extract06 import select
import packs08 as kb


def normalize(s):
    return " ".join(re.findall(r"\w+", s.casefold()))


def run(src, path):
    report = {}
    with kb.connect(path) as db:
        report["inventory"] = dict(db.execute("SELECT name,rows FROM packs ORDER BY name"))
        report["database_bytes"] = Path(path).stat().st_size
        ref = json.loads((src / "capitals").read_text())
        elapsed = []
        correct = found = total = 0
        for r in ref:
            if not r["city"]:
                continue
            total += 1
            start = perf_counter()
            rows = kb.lookup(db, "What is the capital of " + r["country"] + "?", True)
            elapsed.append((perf_counter() - start) * 1000)
            if rows:
                found += 1
                correct += int(normalize(rows[0]["value"]) == normalize(r["city"]))
        report["country_json"] = dict(
            correct=correct, found=found, total=total, median_ms=median(elapsed)
        )
        correct = attempted = excluded = total = 0
        elapsed = []
        with (src / "nqdev").open() as stream:
            for line in stream:
                row = json.loads(line)
                question = row["question"]
                if kb.exact(db, question, pack="nq"):
                    excluded += 1
                    continue
                start = perf_counter()
                rows = kb.related(db, question)
                elapsed.append((perf_counter() - start) * 1000)
                if rows:
                    attempted += 1
                    correct += int(
                        normalize(rows[0]["value"]) in {normalize(x) for x in row["answer"]}
                    )
                total += 1
                if total == 1000:
                    break
        report["nq_open_dev"] = dict(
            correct=correct,
            attempted=attempted,
            total=total,
            excluded=excluded,
            median_ms=median(elapsed),
        )
        items = list(kb.examples(db, ["elements"]))
    hot = json.loads((src / "hotdev").read_text())
    correct = 0
    for item in hot:
        text = " ".join(item["para_a"] + item["para_b"])
        answer, _ = select(text, item["question"])
        correct += int(normalize(answer) == normalize(item["answer"]))
    report["hotpot_dev_two_supports"] = dict(correct=correct, total=len(hot))
    cases = []
    for i, r in enumerate(items):
        if i < 24:
            cases.append(dict(category="training", prompt=r["user"], accept=[r["assistant"]]))
            cases.append(
                dict(
                    category="reworded", prompt="What is the " + r["user"], accept=[r["assistant"]]
                )
            )
        else:
            cases.append(dict(category="untrained", prompt=r["user"], accept=[r["assistant"]]))
    native = evaluate("models/Grove-Facts-v0.8.grove", cases)
    report["facts_native"] = native["categories"]
    report["sha256"] = {
        k: hashlib.sha256((src / k).read_bytes()).hexdigest()
        for k in ("capitals", "nqdev", "hotdev")
    }
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else kb.DEFAULT), indent=2
        )
    )
