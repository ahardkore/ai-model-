import sys, hashlib, random, json, yaml
from pathlib import Path
from collections import Counter
from benchmark09 import tally, normalize
import compare_docs52 as m, compare50, bio29, compare29, mobile20


def biographies(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != compare29.SHA:
        raise ValueError("Reference mismatch")
    records = yaml.load(path.read_bytes(), Loader=yaml.CSafeLoader)
    rng = random.Random(52)
    rng.shuffle(records)
    pool = []
    seen = set()
    for row in records:
        title = row["id"].get("wikipedia")
        date = row.get("bio", {}).get("birthday")
        if not title or not date or title in seen:
            continue
        seen.add(title)
        hit = bio29.lookup(title, allow_title=True)
        if not hit:
            continue
        pool.append((title, hit[0], int(str(date)[:4])))
        if len(pool) == 2:
            a, b = pool
            pool = []
            if a[2] != b[2]:
                yield f"Who was born first, {a[0]} or {b[0]}?", [a[:2], b[:2]], min(
                    a, b, key=lambda r: r[2]
                )[0]


def run(path, leg):
    from itertools import islice

    net = mobile20.load()
    results = {}
    for label, cases in [
        ("hotpot", ((q, docs, ref) for q, docs, _, ref in compare50.cases(path))),
        ("birth", islice(biographies(leg), 100)),
    ]:
        c = Counter()
        results[label] = c
        for q, docs, ref in cases:
            indices = m.bridge50.select(q, docs)
            pair = m.bridge51.link(q, docs, indices)
            old = (
                m.bridge51.focused(net, q, docs, pair)
                if pair
                else m.bridge50.read(net, q, docs, indices)
            )
            result = m.compare(q, docs, indices)
            new = result[0] if result else old
            tally(c, normalize(old) == normalize(ref), normalize(new) == normalize(ref))
            c["compared"] += bool(result)
            c["attempts"] += bool(new)
    return results


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
