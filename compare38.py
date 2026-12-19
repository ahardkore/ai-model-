"""Diagnostic only: does a demonstration share the annotated operator sequence?"""

import re, json, random, sys, gzip
from pathlib import Path
from collections import Counter
import arithmetic38 as model
from benchmark09 import tally


def pattern(code):
    return re.findall(r"[+*/-]", code)


def run(path):
    bank = json.loads(gzip.decompress(model.BANK.read_bytes()))
    rng = random.Random(38)
    scores = Counter()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        q = row["question"]
        expr = re.findall(r"<<([^=<>]+)=", row["answer"])
        target = pattern(" ".join(expr))
        if not target:
            continue

        def match(rows):
            return any(pattern(code) == target for _, code in rows)

        tally(scores, match(rng.sample(bank, 3)), match(model.select(q)))
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
