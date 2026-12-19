from functools import lru_cache
from collections import Counter
from unittest.mock import patch
import json
from accuracy22 import ROOT, norm, audit
from benchmark09 import tally
import audit77, manual78, manual45, evidence33, mobile20


def run():
    net = mobile20.load()
    report = {}
    details = []
    cohorts = {
        v: json.loads((ROOT / v / "exam.json").read_bytes())
        for v in ("v0.22", "v0.44", "v0.77")
    }
    assert list(audit77.cases())
    with patch.object(net, "scored", lru_cache(16)(net.scored)):
        for version, rows in cohorts.items():
            for i, q, *refs in rows:
                orig = evidence33.best(
                    evidence33.evaluate(net, q, evidence33.manual(q))
                )
                hits = [
                    orig[1:4] if orig else None,
                    manual45.predict(net, q),
                    manual78.predict(net, q),
                ]
                exact = [bool(x and norm(x[0]) in set(map(norm, refs))) for x in hits]
                source = [bool(x and int(x[2].split()[-1]) == i) for x in hits]
                for group in (version, "all"):
                    c = report.setdefault(
                        group,
                        {k: Counter() for k in ("answer", "source", "joint", "vs45")},
                    )
                    for key, values in [
                        ("answer", exact),
                        ("source", source),
                        ("joint", [a and b for a, b in zip(exact, source)]),
                        ("vs45", exact[1:]),
                    ]:
                        tally(c[key], values[0], values[-1])
                        c[key]["attempts"] += bool(hits[-1])
                if not all([exact[-1], source[-1]]) or hits[-1] != hits[1]:
                    details.append(
                        dict(
                            id=i,
                            before=hits[1][0] if hits[1] else None,
                            after=hits[2][0] if hits[2] else None,
                            exact=exact[-1],
                            source=source[-1],
                        )
                    )
    return dict(
        scores=report,
        details=details,
        audit={
            k: audit(report["all"][k], target)
            for k, target in [("answer", 90), ("source", 95)]
        },
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
