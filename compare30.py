"""Paired year-only checks against the unchanged v0.29 cohort."""

import sys, json, hashlib, yaml
from collections import Counter
from pathlib import Path
from benchmark09 import tally
import compare29, bio29, bio30


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != compare29.SHA:
        raise ValueError("Reference digest mismatch")
    seen = set()
    counts = Counter()
    for r in yaml.load(path.read_bytes(), Loader=yaml.CSafeLoader):
        title = r["id"].get("wikipedia")
        date = r.get("bio", {}).get("birthday")
        if not title or not date or title in seen:
            counts["excluded"] += 1
            continue
        seen.add(title)
        q = f"What year was {title} born?"
        old = bio29.lookup(q)
        new = bio30.lookup(q)
        year = str(date)[:4]
        tally(counts, bool(old and old[0] == year), bool(new and new[0] == year))
        counts["attempts"] += int(bool(new))
        counts["old_attempts"] += int(bool(old))
    if counts["old"] != 5034:
        raise ValueError("Unexpected baseline")
    return counts


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
