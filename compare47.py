from contextlib import closing
from pathlib import Path
from collections import Counter
import sqlite3, json, sys, packs08, library47 as m
from benchmark09 import normalize, tally


def run(path):
    seen = set()
    scores = {str(k): Counter() for k in (1, 4, 8, 16)}
    with packs08.connect(packs08.DEFAULT) as db, closing(
        sqlite3.connect(m.evidence16.INDEX)
    ) as wiki, closing(sqlite3.connect(m.INDEX)) as simple:
        for line in path.read_text().splitlines()[1000:]:
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            refs = [" " + normalize(a) + " " for a in row["answer"] if normalize(a)]
            first = m.search(q, wiki)
            extra = m.search(q, simple)

            def hits(rows):
                bodies = [" " + normalize(body) + " " for _, body, _ in rows]
                return [any(r in body for r in refs) for body in bodies]

            a = hits(m.merge(q, [first]))
            b = hits(m.merge(q, [first, extra]))
            for k, c in scores.items():
                tally(c, any(a[: int(k)]), any(b[: int(k)]))
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
