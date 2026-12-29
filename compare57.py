from pathlib import Path
from collections import Counter
import csv, hashlib, sys, json, random, sqlite3, subprocess
import numpy as np
from benchmark09 import tally
import recall57 as m, semantic41, workspace

URL = "https://api.github.com/repos/yuhsinliu1993/Quora_QuestionPairs_DL/contents/data/train.csv?ref=98ff8d5240fd23310447bd8444183e50471f3818"


def sample(path):
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                URL,
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "5f28dbe0bb01b39a793f36567d18fe7cf34d20bbca69ff85b131d7c2186f9914"
    ):
        raise ValueError("Reference mismatch")
    rng = random.Random(57)
    seen = set()
    pool = []
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["is_duplicate"] != "1":
                continue
            a, b = row["question1"], row["question2"]
            x, y = tuple(m.words(a)), tuple(m.words(b))
            if not x or not y or x == y or x in seen or y in seen:
                continue
            seen.update((x, y))
            pool.append((a, b))
    return rng.sample(pool, 500)


def run(path):
    cases = sample(path)
    texts = [t for _, t in cases]
    compact = np.stack([m.compact(t) for t in texts])
    db = sqlite3.connect(":memory:")
    db.execute("create table turns(id integer primary key,session,question,answer)")
    db.executemany("insert into turns values(?,'demo',?,'')", enumerate(texts, 1))
    scores = Counter()
    fast = Counter()
    for i, (q, t) in enumerate(cases):
        old = [r[0] - 1 for r in workspace.search(db, "demo", q, 3)]
        ids = m.shortlist(q, texts, compact)
        new = m.rerank(q, texts, ids, semantic41.embed([q] + [texts[j] for j in ids]))
        for c, order in [(scores, new), (fast, ids)]:
            tally(c, i in old[:1], i == order[0])
            c["old_top3"] += i in old
            c["new_top3"] += int(i in order[:3])
            c["shortlist"] += int(i in ids)
    db.close()
    return dict(hybrid=scores, compact=fast)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
