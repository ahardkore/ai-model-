"""Compare the shipped profile to the same short prompt without retrieval."""

import support99
from compare89 import cases, Assistant, teacher11, fetch11, PROFILE, tally, normalize
import json, sys, tempfile, time
from pathlib import Path
from collections import Counter


def run(path, start, count):
    rows = cases(path)[start : start + count]
    assert len(rows) == count
    profiles = json.loads(Path("settings.json").read_text())["profiles"]
    profiles["Short"] = PROFILE
    assert profiles["Reference QA"] == PROFILE
    stats = Counter()
    direct = Counter()
    retained = Counter()
    subset = Counter()
    contains = Counter()
    clock = time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(
                models={teacher11.NAME: str(fetch11.MODEL)},
                profiles=profiles,
                index=False,
                packs_db=Path(d) / "packs.db",
            ),
            Path(d) / "db",
        )
        try:
            for i, (q, ref) in enumerate(rows):
                _, old = app.ask(q, "base" + str(i), teacher11.NAME, "Short")
                route, new = app.ask(q, "test" + str(i), teacher11.NAME, "Reference QA")
                if route.startswith("Reference QA ·"):
                    new, sep, excerpt = new.rpartition("\n\nReference consulted: ")
                    assert sep and excerpt
                tally(
                    direct,
                    normalize(old) == normalize(ref),
                    normalize(new) == normalize(ref),
                )
                if route.startswith("Reference QA ·"):
                    label, quote = excerpt.split("\n“", 1)
                    title = label.split(" · ")[0]
                    if not support99.supported(new, title, quote):
                        tally(
                            retained,
                            normalize(new) == normalize(ref),
                            normalize(old) == normalize(ref),
                        )
                        new = old
                a, b, r = map(normalize, (old, new, ref))
                tally(stats, a == r, b == r)
                if route.startswith("Reference QA ·"):
                    tally(subset, a == r, b == r)
                tally(contains, f" {r} " in f" {a} ", f" {r} " in f" {b} ")
        finally:
            if app.engine:
                app.engine.close()
    return dict(
        start=start,
        exact=stats,
        direct=direct,
        retained=retained,
        retrieved=subset,
        contains=contains,
        seconds=round(time.monotonic() - clock, 2),
    )


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
