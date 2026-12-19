import json, sys
from pathlib import Path
from collections import Counter
from benchmark09 import tally, normalize
import web46, rank13, packs08, facts14, music15


def run(path):
    seen = set()
    scores = Counter()
    with packs08.connect(packs08.DEFAULT) as db:
        for line in path.read_text().splitlines()[1000:]:
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            gold = set(map(normalize, row["answer"]))
            extra = web46.candidates(q)
            match = facts14.movie(q) or music15.lookup(q)
            if match or not extra:
                continue
            lex = rank13.candidates(db, q)
            a = rank13.rank(q, lex)
            b = web46.rank(q, lex, extra)

            def hit(r):
                return bool(r and normalize(r[0]["value"]) in gold)

            tally(scores, hit(a), hit(b))
            scores["selected"] += int(b[0] in extra)
            scores["available"] += any(normalize(r["value"]) in gold for r in extra)
    return dict(exam_size=len(seen), eligible=scores)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
