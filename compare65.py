from pathlib import Path
from collections import Counter
from contextlib import closing
import json, sys, sqlite3, numpy as np
import dense64, select65
import fact48 as m, library47, packs08
from benchmark09 import normalize, tally


def run(path, count, skip=0, weight=0):
    stats = Counter()
    seen = set()
    scores = Counter()
    with packs08.connect(packs08.DEFAULT) as db, closing(
        sqlite3.connect(library47.evidence16.INDEX)
    ) as wiki, closing(sqlite3.connect(library47.INDEX)) as simple:
        for line in path.read_text().splitlines()[1000:]:
            if len(seen) >= count + skip:
                break
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            if len(seen) <= skip:
                continue
            gold = set(map(normalize, row["answer"]))
            match = m.facts14.movie(q) or m.music15.lookup(q)
            if match:
                old = new = match[0]
            else:
                rows = m.rank13.candidates(db, q)
                if not rows:
                    tally(scores, False, False)
                    continue
                passages = library47.merge(
                    q, [library47.search(q, src) for src in (wiki, simple)]
                )
                lex, dense = dense64.pool(db, q, rows, passages)

                def value(item):
                    return item[0]["value"]

                def hit(item):
                    return normalize(value(item)) in gold

                old = value(dense64.pick(lex + dense, 80))
                items, logits = select65.shortlist(q, lex, dense)
                new = value(select65.pick(items, logits, weight))
                for w in (0, 0.1, 0.25, 0.5, 1):
                    good = hit(select65.pick(items, logits, w))
                    stats[str(w) + "_fixed"] += int(good and normalize(old) not in gold)
                    stats[str(w) + "_lost"] += int(not good and normalize(old) in gold)
            tally(scores, normalize(old) in gold, normalize(new) in gold)
            scores["attempts"] += bool(new)
    return dict(results=scores, diagnostic=stats)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]),
                int(sys.argv[2]),
                int(sys.argv[3]),
                float(sys.argv[4]),
            ),
            indent=2,
        )
    )
