"""bAbI test stories: original compact extraction vs explicit state tracking."""

import sys, json, hashlib, subprocess
from pathlib import Path
from collections import Counter
import extract19, track24
from benchmark09 import tally

REV = "4eec02fc619f96555a5f686fc7463d8a78f681a2"
TASKS = [
    "qa1_single-supporting-fact",
    "qa2_two-supporting-facts",
    "qa3_three-supporting-facts",
]


def examples(path):
    body = []
    for line in path.read_text().splitlines():
        number, content = line.split(" ", 1)
        if number == "1":
            body = []
        if "\t" in content:
            q, y, _ = content.split("\t")
            yield " ".join(body), q.strip(), y.strip()
        else:
            body.append(content)


def run(folder, tasks=TASKS, solver=track24.solve):
    folder.mkdir(parents=True, exist_ok=True)
    digests = {}
    groups = {}
    total = Counter()
    for task in tasks:
        for split in ("train", "test"):
            path = folder / f"{task}_{split}.txt"
            if not path.exists():
                subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "-H",
                        "Accept: application/vnd.github.raw+json",
                        f"https://api.github.com/repos/1202kbs/MemN2N-Tensorflow/contents/bAbI/en-10k/{path.name}?ref={REV}",
                        "-o",
                        str(path),
                    ],
                    check=True,
                timeout=900,
                )
            digests[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            if split == "train":
                seen = {(b, q) for b, q, _ in examples(path)}
        counts = Counter()
        groups[task] = counts
        for body, q, y in examples(path):
            if (body, q) in seen:
                counts["excluded"] += 1
                continue
            seen.add((body, q))
            old = extract19.select(body, q)[0]
            result = solver(body, q)
            counts["attempts"] += int(bool(result))
            tally(counts, old == y, bool(result and result[0] == y))
        total.update(counts)
    return dict(groups=groups, total=total, sha256=digests)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
