import sqlite3, json, random, sys, hashlib
from pathlib import Path
from collections import Counter
import numpy as np
import train06, rank42 as m
from benchmark09 import tally


def cases(path, n):
    rows = list(train06.load(path))
    texts = list(dict.fromkeys(row[2] for row in rows))
    db = sqlite3.connect(":memory:")
    db.execute("create virtual table docs using fts5(body,tokenize='porter unicode61')")
    db.executemany("insert into docs values(?)", ((body,) for body in texts))
    db.commit()
    for _, _, gold, q, _ in random.Random(42).sample(rows, n):
        terms = m.evidence16.terms(q)
        query = " OR ".join('"' + t + '"' for t in terms)
        candidates = (
            list(
                db.execute(
                    "select rowid,body from docs where docs match ? order by rank limit 12",
                    (query,),
                )
            )
            if terms
            else []
        )
        yield q, candidates, gold
    db.close()


def fit(path):
    x = []
    y = []
    for q, rows, gold in cases(path, 1500):
        bodies = [b for _, b in rows]
        if len(rows) == 12 and gold in bodies:
            x.append(m.features(q, rows))
            y.append(bodies.index(gold))
    x = np.stack(x)
    std = x.std((0, 1)) + 1e-5
    x = (x - x.mean(1, keepdims=True)) / std
    w = np.zeros(x.shape[-1])
    n = len(y)
    for _ in range(300):
        z = x @ w
        z = np.exp(z - z.max(1, keepdims=True))
        z /= z.sum(1, keepdims=True)
        z[np.arange(n), y] -= 1
        w -= 0.12 * ((x * z[:, :, None]).sum((0, 1)) / n + 0.01 * w)
    np.savez_compressed(m.MODEL, weights=w / std)
    m.load.cache_clear()
    return n


def evaluate(cases):
    counts = Counter()
    for q, rows, gold in cases:
        a = [b for _, b in rows]
        b = [text for _, text in m.rank(q, rows)]
        tally(counts, gold in a[:1], gold in b[:1])
        counts["old_top4"] += int(gold in a[:4])
        counts["new_top4"] += int(gold in b[:4])
        counts["available"] += int(gold in a)
    return counts


def manual():
    for ref, q, *_ in json.loads(
        (Path(__file__).parent / "releases/v0.22/exam.json").read_bytes()
    ):
        gold = (
            m.evidence33.manuals21.index()
            .execute("select body from passages where rowid=?", (ref,))
            .fetchone()[0]
        )
        yield q, m.evidence33.manual(q, limit=12), gold


if __name__ == "__main__":
    n = fit(Path(sys.argv[1]))
    print(
        json.dumps(
            dict(
                training=n,
                dev=evaluate(cases(Path(sys.argv[2]), 500)),
                manual=evaluate(manual()),
                sha256=hashlib.sha256(m.MODEL.read_bytes()).hexdigest(),
            ),
            indent=2,
        )
    )
