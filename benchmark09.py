"""Paired out-of-sample comparison. No cross-task aggregate accuracy."""

from pathlib import Path
from collections import Counter
import hashlib, json, random, sys
import choice08, choice09, train08, train06, extract06, extract09
import packs08, retrieval09
from evaluate08 import normalize


def tally(result, baseline, new):
    result["total"] += 1
    result["old"] += int(baseline)
    result["new"] += int(new)
    result["fixed"] += int(new and not baseline)
    result["regressed"] += int(baseline and not new)


def choices(root):
    seen = {
        tuple(choice08.tokens(q))
        for split in ("train", "dev")
        for _, q, _, _ in train08.examples(root, split)
    }
    out = {}
    skip = 0
    for name, q, a, y in train08.examples(root, "test"):
        if name == "CommonsenseQA":
            continue
        key = tuple(choice08.tokens(q))
        if key in seen:
            skip += 1
            continue
        seen.add(key)
        old = choice08.predict(q, a)
        new = int(choice09.scores(choice09.features(q, a)).argmax())
        tally(out.setdefault(name, Counter()), old == y, new == y)
    return out, skip


def nq(root):
    result = Counter()
    prior = Counter()
    seen = set()
    with packs08.connect(packs08.DEFAULT) as db:
        with (root / "nqdev").open() as f:
            for i, line in enumerate(f):
                row = json.loads(line)
                q = row["question"]
                key = packs08.norm(q)
                if key in seen or packs08.exact(db, q, pack="nq"):
                    continue
                seen.add(key)
                gold = {normalize(x) for x in row["answer"]}

                def hit(rows, gold=gold):
                    return bool(rows) and normalize(rows[0]["value"]) in gold

                tally(
                    prior if i < 1000 else result,
                    hit(packs08.related(db, q)),
                    hit(retrieval09.related(db, q)),
                )
    return result, prior


def reading(path, needed):
    ids = {x["id"] for x in json.loads(Path("releases/v0.6/initial.json").read_text())}
    all_rows = list(train06.load(path))
    known = {r[2] for r in all_rows if r[1] in ids}
    prior = Counter()
    result = Counter()
    seen = set()
    random.Random(909).shuffle(all_rows)
    for _, key, body, q, refs in all_rows:
        if key in ids:
            out = prior
        elif body not in known and normalize(q) not in seen and result["total"] < needed:
            out = result
        else:
            continue
        seen.add(normalize(q))
        exact = []
        for name, reader in [("old", extract06), ("new", extract09)]:
            answer = reader.select(body, q)[0]
            em, f1 = map(max, zip(*(train06.metrics(answer, r["text"]) for r in refs), strict=False))
            exact.append(em)
            out[name + "_f1"] += f1
        tally(out, *exact)
    for out in (prior, result):
        for name in ("old_f1", "new_f1"):
            out[name] /= out["total"]
    assert result["total"] == needed
    return result, prior


def run(root, dev):
    scores, skip = choices(root)
    scores["nq"], old_nq = nq(root)
    remaining = 10000 - sum(s["total"] for s in scores.values())
    scores["squad"], old_squad = reading(dev, remaining)
    return dict(
        fresh=scores,
        excluded_science=skip,
        previous=dict(nq=old_nq, squad=old_squad),
        sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                root / "nqdev",
                root / "qa2.zip",
                dev,
                choice09.VECTORS,
                choice09.MODEL,
                extract09.MODEL,
            ]
        },
    )


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
