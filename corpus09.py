"""Make an offline pretraining corpus and chat continuation from named installed packs."""

from pathlib import Path
import argparse, hashlib, json, random, re
import packs08


def prepare(db, folder, names, limit, seed=909):
    folder.mkdir(parents=True, exist_ok=False)
    stats = {}
    sets = {"train": [], "valid": []}
    seen = set()
    rng = random.Random(seed)
    for name in names:
        source = db.execute("SELECT * FROM packs WHERE name=?", (name,)).fetchone()
        if not source:
            raise ValueError("Install " + name)
        pool = []
        n = 0
        for r in db.execute(
            "SELECT subject,relation,value FROM facts WHERE pack=? ORDER BY rowid", (name,)
        ):
            head, relation, body = r
            if len(body) < 35 or not re.search("[a-zA-Z]", body) or any(ord(c) < 32 for c in body):
                continue
            n += 1
            item = (head, relation, body)
            if len(pool) < limit:
                pool.append(item)
            else:
                slot = rng.randrange(n)
                if slot < limit:
                    pool[slot] = item
        stats[name] = dict(source=dict(source), eligible=n, selected=0)
        for head, relation, body in pool:
            digest = hashlib.sha256(packs08.norm(body).encode()).digest()
            if digest in seen:
                continue
            seen.add(digest)
            # Group all senses and sources of a subject in the same split.
            split = (
                "valid" if hashlib.sha256(packs08.norm(head).encode()).digest()[0] < 26 else "train"
            )
            sets[split].append((head, relation, body))
            stats[name]["selected"] += 1
    for split, items in sets.items():
        rng.shuffle(items)
        if not items:
            raise ValueError("Increase sample size to populate both splits")
        with (folder / (split + ".txt")).open("w") as text, (folder / (split + ".jsonl")).open(
            "w"
        ) as chat:
            for head, rel, body in items:
                print(f"{head} ({rel}): {body}", file=text)
                question = (
                    head
                    if rel in ("answer", "worked solution")
                    else f"What is the {rel} of {head}?"
                )
                print(json.dumps(dict(user=question, assistant=body)), file=chat)
    (folder / "sources.json").write_text(json.dumps(stats, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("names", nargs="+")
    p.add_argument("--limit", type=int, default=5000)
    p.add_argument("--db", default=packs08.DEFAULT)
    a = p.parse_args()
    with packs08.connect(a.db) as db:
        prepare(db, a.folder, a.names, a.limit)
