from pathlib import Path
from collections import Counter
from contextlib import closing
import json, sys, sqlite3, numpy as np
import fact48 as m, library47, packs08
from benchmark09 import normalize, tally


def run(path, count, skip=0, weight=20):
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
                base, boost, quotes = m.signals(q, rows, passages)
                combined = base + 2 * boost
                ids, sims = m.semantic_candidates(q, rows, combined)
                i = np.argmax(combined)
                j = ids[np.argmax(combined[ids] + weight * sims)]
                scores_pool = [normalize(rows[k]["value"]) in gold for k in ids]
                scores0 = bool(scores_pool[0])
                stats["reachable"] += any(scores_pool)
                for w in (2, 4, 6, 10, 20):
                    hit = scores_pool[np.argmax(combined[ids] + w * sims)]
                    stats[str(w) + "_fixed"] += int(hit and not scores0)
                    stats[str(w) + "_lost"] += int(scores0 and not hit)
                old = rows[i]["value"]
                new = rows[j]["value"]
                scores["changed"] += int(normalize(old) != normalize(new))
                scores["quoted"] += int(bool(quotes[j]))
                scores["quoted_correct"] += int(
                    bool(quotes[j]) and normalize(new) in gold
                )
            tally(scores, normalize(old) in gold, normalize(new) in gold)
            scores["attempts"] += bool(new)
    return dict(results=scores, diagnostic=stats)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), *map(int, sys.argv[2:])), indent=2))
