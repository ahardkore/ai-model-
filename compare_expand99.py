"""Check top passage answer-string coverage, not generated correctness."""

from pathlib import Path
import sys, json
from collections import Counter
from benchmark09 import tally
from train06 import normalize
import quality99, expand99, context99, evidence97, cross74, sources98


def run(path):
    if not expand99.INDEX.exists() or not evidence97.INDEX.exists():
        raise FileNotFoundError("Build both indexes")
    report = Counter()
    pool = Counter()
    used = 0
    for q, a, _ in quality99.facts(path):
        base = evidence97.shortlist(q)
        rows = expand99.candidates(q, base)
        scores = cross74.scores(q, [f"{t}: {b}" for t, b, _ in rows])
        ref = f" {normalize(a)} "

        def matches(r):
            return (
                ref
                in " " + normalize(r[0] + " " + sources98.excerpt(q, r[1], 360)) + " "
            )

        def best(n):
            if not n:
                return None
            i = int(scores[:n].argmax())
            return rows[i] if scores[i] >= 3 else None

        old = best(len(base))
        new = best(len(rows))
        used += bool(new and new[2] == "DBpedia 2014")
        tally(report, bool(old and matches(old)), bool(new and matches(new)))
        tally(pool, any(map(matches, base)), any(map(matches, rows)))
    return dict(top=report, pool=pool, dbpedia_selected=used)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
