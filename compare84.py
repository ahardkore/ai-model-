"""Free response. No options passed to either solver."""

import tempfile, sys, json, time
from pathlib import Path
from collections import Counter
import books, book73, library84, compare79, train06, mobile20
from benchmark09 import tally


def run(skip, count):
    paragraphs, cases = compare79.data(Path(sys.argv[1]))
    mobile20.load()
    results = {k: Counter() for k in ("exact", "source", "joint", "supported_exact")}
    checks = Counter()
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "db"
        file = Path(d) / "library.txt"
        file.write_text("\n\n".join(paragraphs))
        books.learn(db, "s", file)
        for q, options, y, ref in cases[skip : skip + count]:
            hits = []
            sources = []
            for name, fn in [
                ("old", lambda: book73.choose(q, books.candidates(db, "s", q))),
                ("new", lambda: library84.select(db, "s", q)),
            ]:
                t = time.monotonic()
                hit = fn()
                checks[name + "_seconds"] += time.monotonic() - t
                if hit:
                    v, quote, row = hit
                    assert v in quote and quote in row[-1]
                    checks[name + "_quoted"] += 1
                    em, f1 = train06.metrics(v, options[y])
                    hits.append(bool(em))
                    checks[name + "_f1_sum"] += float(f1)
                    sources.append(bool(quote and quote in ref))
                else:
                    hits.append(False)
                    sources.append(False)
            tally(results["exact"], *hits)
            tally(results["source"], *sources)
            tally(results["joint"], *(a and b for a, b in zip(hits, sources)))
            if ref:
                tally(results["supported_exact"], *hits)
    return dict(skip=skip, results=results, checks=checks)


if __name__ == "__main__":
    print(json.dumps(run(*map(int, sys.argv[2:])), indent=2))
