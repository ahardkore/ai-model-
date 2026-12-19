"""Frozen manual transfer exam; questions and references never enter retrieval together."""

import json, gzip, hashlib
from collections import Counter
from accuracy22 import ROOT, norm
from benchmark09 import tally
import answer43, evidence33, manuals21

D = ROOT / "v0.44"


def cases():
    for line in (D / "frozen.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        data = (ROOT.parent / name).read_bytes()
        if name == "accuracy22.py":
            # Only the post-exam report registration was added to this file.
            data = data.replace(
                b'    add("Frozen manual transfer (40 new)", "manual", "v0.44/results.json", "scores")\n',
                b"",
            )
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(name)
    bank = json.loads(gzip.decompress(manuals21.DATA.read_bytes()))
    seen = {r[0] for r in json.loads((ROOT / "v0.22/exam.json").read_bytes())}
    for i, q, *refs in json.loads((D / "exam.json").read_bytes()):
        name, text, split = bank[i - 1]
        if (
            i in seen
            or split != "valid"
            or not any(norm(a) in norm(text) for a in refs)
        ):
            raise ValueError(i)
        seen.add(i)
        yield i, name, q, refs


def run():
    exam = list(cases())
    net = evidence33.mobile20.load()
    scores = Counter()
    details = []
    for i, name, q, refs in exam:
        rows = evidence33.manual(q, limit=12)
        old, new = answer43.compare(net, q, rows)

        def hit(row):
            return bool(row and norm(row[1]) in set(map(norm, refs)))

        def ids(pool):
            return [int(x.split()[-1]) for x, _ in pool]

        ranked = answer43.rank42.rank(q, rows)
        top = ids(ranked[:4])
        source = int(new[3].split()[-1]) if new else None
        tally(scores, hit(old), hit(new))
        scores["attempts"] += int(bool(new))
        scores["pool"] += int(i in ids(rows))
        scores["top4"] += int(i in top)
        scores["source"] += int(i == source)
        details.append(
            dict(
                ref=i,
                manual=name,
                top4=top,
                selected=source,
                old_correct=hit(old),
                new_correct=hit(new),
                answer=new[1] if new else None,
            )
        )
    return dict(scores=scores, details=details)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
