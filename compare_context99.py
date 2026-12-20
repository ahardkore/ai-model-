import sys, json, tempfile, time
from collections import Counter
from pathlib import Path
from compare89 import Assistant, cases, PROFILE, normalize, teacher11, fetch11, tally
from memory import messages
import context99


def run(path, start, count):
    rows = cases(path)[start : start + count]
    assert len(rows) == count
    stats = Counter()
    subset = Counter()
    contains = Counter()
    clock = time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(
                models={teacher11.NAME: str(fetch11.MODEL)},
                profiles={"Short": PROFILE},
                index=False,
                packs_db=Path(d) / "packs.db",
            ),
            Path(d) / "db",
        )
        try:
            for i, (q, ref) in enumerate(rows):
                route, old = app.ask(q, str(i), teacher11.NAME, "Short")
                new = old
                hit = context99.retrieve(q) if route == teacher11.NAME else None
                if hit:
                    prompt = messages(q, PROFILE, [], app.engine.tokenize)
                    new = teacher11.complete(app.engine, context99.augment(prompt, hit))
                a, b, r = map(normalize, (old, new, ref))
                tally(stats, a == r, b == r)
                if hit:
                    tally(subset, a == r, b == r)
                tally(contains, f" {r} " in f" {a} ", f" {r} " in f" {b} ")
        finally:
            if app.engine:
                app.engine.close()
    return dict(
        start=start,
        exact=stats,
        retrieved=subset,
        contains=contains,
        seconds=round(time.monotonic() - clock, 2),
    )


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
