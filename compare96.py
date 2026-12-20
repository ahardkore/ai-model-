import sys, json, time, sqlite3
from contextlib import closing
from pathlib import Path
from collections import Counter
from benchmark09 import tally
from compare95 import sample
import choice96


def run(source, db, start, count):
    report = {k: Counter() for k in ("exact", "quote", "joint", "full", "cited")}
    t = time.monotonic()
    with closing(sqlite3.connect(db)) as con:
        chunks = {
            (b, i): s
            for b, i, s in con.execute(
                "SELECT book,seq,body FROM book_text WHERE session=?", ("test",)
            )
        }
    for q, opts, y, ref in sample(source, start, count):
        both = []
        for i, row, quote in choice96.pair(db, "test", q, opts):
            if row:
                bounds = list(map(int, str(row[2]).split("–")))
                assert quote in "".join(
                    chunks[row[1], k] for k in range(bounds[0], bounds[-1] + 1)
                )
            cited = bool(quote and quote in ref)
            both.append(
                (
                    i == y,
                    cited,
                    i == y and cited,
                    bool(quote and quote == ref),
                    bool(row),
                )
            )
        for c, values in zip(report.values(), zip(*both)):
            tally(c, *values)
    return dict(start=start, report=report, seconds=time.monotonic() - t)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
