"""Paired tracking evaluation. Download and deduplicate using the v24 harness."""

import hashlib, json, sys, subprocess
from pathlib import Path
from collections import Counter
from benchmark09 import tally
import compare24, track24, track66, route53

TASKS = ["qa11_basic-coreference", "qa12_conjunction", "qa13_compound-coreference"]


def run(folder):
    folder.mkdir(parents=True, exist_ok=True)
    report = {"groups": {}, "sha256": {}}
    for task in TASKS + compare24.TASKS:
        for split in ("train", "test"):
            path = folder / f"{task}_{split}.txt"
            if not path.exists():
                url = f"https://api.github.com/repos/1202kbs/MemN2N-Tensorflow/contents/bAbI/en-10k/{path.name}?ref={compare24.REV}"
                subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "-H",
                        "Accept: application/vnd.github.raw+json",
                        url,
                        "-o",
                        str(path),
                    ],
                    check=True,
                timeout=900,
                )
            report["sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            if split == "train":
                seen = {(b, q) for b, q, _ in compare24.examples(path)}
        scores = Counter()
        for b, q, y in compare24.examples(path):
            if (b, q) in seen:
                scores["excluded"] += 1
                continue
            seen.add((b, q))
            old = track24.solve(b, q)
            new = track66.solve(b, q)
            route = route53.route(b + " " + q)
            tally(scores, bool(old and old[0] == y), bool(new and new[0] == y))
            scores["routed_correct"] += int(
                bool(
                    route
                    and route[0] == "Location tracker"
                    and route[1].split(" · ")[0] == y
                )
            )
            scores["missing"] += int(not new)
        report["groups"][task] = scores
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
