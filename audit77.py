"""Internal source-derived questions, disjoint from the two previous manual exams."""

import json, gzip, hashlib
from collections import Counter
from functools import lru_cache
from unittest.mock import patch
from accuracy22 import ROOT, norm, audit
from benchmark09 import tally
import manual45, evidence33, manuals21

DIR = ROOT / "v0.77"


def cases():
    for line in (DIR / "frozen.sha256").read_text().splitlines():
        digest, path = line.split("  ", 1)
        if hashlib.sha256((ROOT.parent / path).read_bytes()).hexdigest() != digest:
            raise ValueError(path)
    bank = json.loads(gzip.decompress(manuals21.DATA.read_bytes()))
    seen = {
        r[0]
        for version in ("v0.22", "v0.44")
        for r in json.loads((ROOT / version / "exam.json").read_bytes())
    }
    for i, q, *refs in json.loads((DIR / "exam.json").read_bytes()):
        name, body, split = bank[i - 1]
        if (
            i in seen
            or split != "valid"
            or not refs
            or not all(norm(x) in norm(body) for x in refs)
        ):
            raise ValueError(i)
        seen.add(i)
        yield i, q, refs


def run():
    net = evidence33.mobile20.load()
    answers = Counter()
    sources = Counter()
    details = []
    with patch.object(net, "scored", lru_cache(12)(net.scored)):
        for i, q, refs in cases():
            prior = evidence33.best(evidence33.evaluate(net, q, evidence33.manual(q)))
            current = manual45.predict(net, q)
            old = prior[1:4] if prior else None
            matches = [
                bool(hit and norm(hit[0]) in set(map(norm, refs)))
                for hit in (old, current)
            ]
            correct = [
                bool(hit and int(hit[2].split()[-1]) == i) for hit in (old, current)
            ]
            tally(answers, *matches)
            tally(sources, *correct)
            answers["attempts"] += bool(current)
            sources["attempts"] += bool(current)
            details.append(
                dict(
                    id=i,
                    answer=current[0] if current else None,
                    source=current[2] if current else None,
                    exact=matches[1],
                    cited=correct[1],
                )
            )
    return dict(answers=audit(answers, 90), sources=audit(sources, 95), details=details)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
