import sys, json, tempfile, sqlite3
from contextlib import closing
from pathlib import Path
from collections import Counter
import choice79, choice83, compare79, books
from benchmark09 import tally


def run(skip, count):
    paragraphs, cases = compare79.data(Path(sys.argv[1]))
    report = {
        k: Counter() for k in ["exact", "source", "joint", "full_reference", "cited"]
    }
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "db"
        file = Path(d) / "lib.txt"
        file.write_text("\n\n".join(paragraphs))
        books.learn(db, "s", file)
        with closing(sqlite3.connect(db)) as con:
            chunks = dict(con.execute("SELECT seq,body FROM book_text"))
        for q, opts, y, ref in cases[skip : skip + count]:
            results = []
            for solver in (choice79, choice83):
                i, row, quote = solver.select(db, "s", q, opts)
                if row:
                    bounds = list(map(int, str(row[2]).split("–")))
                    original = "".join(
                        chunks[i] for i in range(bounds[0], bounds[-1] + 1)
                    )
                    assert quote in row[-1] and quote in original
                source = bool(quote and quote in ref)
                results.append(
                    (
                        i == y,
                        source,
                        source and i == y,
                        bool(quote and quote == ref),
                        bool(row),
                    )
                )
            for c, pair in zip(report.values(), zip(*results)):
                tally(c, *pair)
    return dict(skip=skip, results=report)


if __name__ == "__main__":
    print(json.dumps(run(*map(int, sys.argv[2:])), indent=2))
