import json, sys, random, sqlite3
from pathlib import Path
from collections import Counter
from benchmark09 import tally
import answer43, evidence33, train06
from accuracy22 import norm


def cases(path):
    if not path:
        for _, q, *refs in json.loads(
            (Path(__file__).parent / "releases/v0.22/exam.json").read_bytes()
        ):
            yield q, refs, evidence33.manual(q, limit=12)
        return
    data = list(train06.load(path))
    db = sqlite3.connect(":memory:")
    db.execute("create virtual table docs using fts5(body,tokenize='porter unicode61')")
    db.executemany(
        "insert into docs values(?)", ((b,) for b in dict.fromkeys(r[2] for r in data))
    )
    for _, _, _, q, answers in random.Random(43).sample(data, 100):
        query = " OR ".join('"' + t + '"' for t in evidence33.evidence16.terms(q))
        rows = (
            list(
                db.execute(
                    "select rowid,body from docs where docs match ? order by rank limit 12",
                    (query,),
                )
            )
            if query
            else []
        )
        yield q, [r["text"] for r in answers], rows
    db.close()


def run(path):
    net = evidence33.mobile20.load()
    scores = Counter()
    for q, refs, rows in cases(path):
        old, new = answer43.compare(net, q, rows)

        def hit(row):
            return bool(row and norm(row[1]) in set(map(norm, refs)))

        tally(scores, hit(old), hit(new))
        scores["attempts"] += int(bool(new))
    return dict(scores=scores)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]) if len(sys.argv) > 1 else None), indent=2))
