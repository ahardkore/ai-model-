"""Paired NQ evaluation, identical question pool and normalization to train13."""

import json, sys
from collections import Counter
from pathlib import Path
from benchmark09 import normalize, tally
import music15, facts14, packs08, rank13


def run(path):
    scores = Counter()
    seen = set()
    if not music15.INDEX.exists() or not facts14.INDEX.exists():
        raise FileNotFoundError("Run build14.py and build15.py first")
    with packs08.connect(packs08.DEFAULT) as db:
        for line in path.read_text().splitlines()[1000:]:
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            gold = set(map(normalize, row["answer"]))
            rows = rank13.related(db, q)
            old = rows[0]["value"] if rows else ""
            film = facts14.movie(q)
            old = film[0] if film else old
            match = None if film else music15.lookup(q)
            new = match[0] if match else old
            scores["music_matches"] += int(bool(match))
            tally(scores, normalize(old) in gold, normalize(new) in gold)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
