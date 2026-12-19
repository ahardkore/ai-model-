from collections import Counter
import json
from accuracy22 import ROOT, norm
from benchmark09 import tally
import manual45 as m


def run():
    net = m.evidence33.mobile20.load()
    report = {}
    for version in ("v0.44", "v0.22"):
        cases = json.loads((ROOT / version / "exam.json").read_bytes())
        scores = Counter()
        details = []
        if version == "v0.44":
            baseline = {
                r["ref"]: r["new_correct"]
                for r in json.loads((ROOT / version / "results.json").read_bytes())[
                    "details"
                ]
            }
        else:
            prior = json.loads((ROOT / "v0.43/manual.json").read_bytes())["scores"]
            assert prior["new"] == prior["total"] == len(cases)
            baseline = {i: True for i, *_ in cases}
        for i, q, *refs in cases:
            hit = m.predict(net, q)
            ok = bool(hit and norm(hit[0]) in set(map(norm, refs)))
            scores["attempts"] += bool(hit)
            tally(scores, baseline[i], ok)
            scores["source"] += bool(hit and int(hit[2].split()[-1]) == i)
            details.append(
                dict(
                    ref=i,
                    answer=hit[0] if hit else None,
                    correct=ok,
                    source=hit[2] if hit else None,
                )
            )
        report[version] = dict(scores=scores, details=details)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
