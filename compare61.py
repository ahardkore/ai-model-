"""Paired supplied-document answers; keep extraction and fallback identical."""

from pathlib import Path
from collections import Counter
from itertools import islice
from unittest.mock import patch
import sys, json
from audit52 import biographies, m, mobile20, normalize, tally


def run(path):
    net = mobile20.load()
    cases = biographies(path)
    report = {}
    for name, n in [("retest", 100), ("additional", 300)]:
        c = Counter()
        for q, docs, ref in islice(cases, n):
            ids = m.bridge50.select(q, docs)
            with patch.object(m, "comparison_dates", m.bio30.dates):
                old = m.compare(q, docs, ids)
            new = m.compare(q, docs, ids)
            if not old or not new:
                pair = m.bridge51.link(q, docs, ids)
                fallback = (
                    m.bridge51.focused(net, q, docs, pair)
                    if pair
                    else m.bridge50.read(net, q, docs, ids)
                )
            hits = []
            for label, result in [("before", old), ("after", new)]:
                c[label + "_explicit"] += bool(result)
                hits.append(
                    normalize(result[0] if result else fallback) == normalize(ref)
                )
            tally(c, *hits)
        report[name] = c
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
