"""Top passage reading on a paired NQ sample."""

import json, random, sys
from collections import Counter
from pathlib import Path
from benchmark09 import normalize, tally
import library47 as m, mobile20, packs08


def run(path):
    seen = set()
    rows = []
    scores = Counter()
    with packs08.connect(packs08.DEFAULT) as db:
        for line in path.read_text().splitlines()[1000:]:
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            rows.append(row)
    net = mobile20.load()
    with m.closing(m.sqlite3.connect(m.evidence16.INDEX)) as a, m.closing(
        m.sqlite3.connect(m.INDEX)
    ) as b:
        for row in random.Random(47).sample(rows, 150):
            q = row["question"]
            gold = set(map(normalize, row["answer"]))
            first = m.search(q, a)
            expanded = m.search(q, b)
            cache = {}

            def answer(groups):
                ranked = m.merge(q, groups)
                if not ranked:
                    return ""
                body = ranked[0][1]
                if body not in cache:
                    cache[body] = net.select(body, q)[0]
                return cache[body]

            old = answer([first])
            new = answer([first, expanded])
            tally(scores, normalize(old) in gold, normalize(new) in gold)
            scores["attempts"] += bool(new)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
