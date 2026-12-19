import sys, json
from pathlib import Path
from collections import Counter
import rank28, dense28, rank13, packs08, facts14, music15
from benchmark09 import normalize, tally


def run(path, learned=True):
    seen = set()
    scores = Counter()
    with packs08.connect(packs08.DEFAULT) as db:
        if (
            not dense28.dense(db, "example")
            or not music15.INDEX.exists()
            or not facts14.INDEX.exists()
        ):
            raise ValueError("Build optional indexes first")
        for line in path.read_text().splitlines()[1000:]:
            row = json.loads(line)
            q = row["question"]
            key = packs08.norm(q)
            if key in seen or packs08.exact(db, q, pack="nq"):
                continue
            seen.add(key)
            gold = set(map(normalize, row["answer"]))
            match = facts14.movie(q) or music15.lookup(q)
            lex = rank13.candidates(db, q)
            semantic = dense28.dense(db, q)
            fused = dense28.fuse(lex, semantic)
            hits = []
            for name, pool in [("old", lex), ("new", fused)]:
                ranked = (
                    rank28.rank(q, pool, lex, semantic)
                    if learned and name == "new"
                    else rank13.rank(q, pool)
                )
                pred = match[0] if match else ranked[0]["value"] if ranked else ""
                hits.append(normalize(pred) in gold)
                scores[name + "_pool"] += any(
                    normalize(r["value"]) in gold for r in pool
                )
                scores[name + "_top3"] += any(
                    normalize(r["value"]) in gold for r in ranked
                )
                if name == "new":
                    scores["attempts"] += bool(pred)
            tally(scores, *hits)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), "--fusion" not in sys.argv), indent=2))
