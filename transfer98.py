from pathlib import Path
import json, sys, tempfile
from collections import Counter
from assistant import Assistant
import fetch11, teacher11, compare89, consult98
from benchmark09 import tally
from train06 import normalize


def run(path, start, count):
    sample = compare89.cases(path)[start : start + count]
    assert len(sample) == count
    report = Counter()
    checks = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        app = Assistant(
            dict(
                models={teacher11.NAME: str(fetch11.MODEL)},
                profiles={"Short": compare89.PROFILE},
                index=False,
                packs_db=Path(tmp) / "packs.db",
            ),
            Path(tmp) / "db",
        )
        for i, (q, a) in enumerate(sample):
            route, base = app.ask(q, str(i), teacher11.NAME, "Short")
            hit = consult98.lookup(q) if route == teacher11.NAME else None
            if hit:
                assert hit[0] in hit[1]
            checks["reader_exact"] += int(
                bool(hit and normalize(hit[0]) == normalize(a))
            )
            new = base
            if consult98.pick(hit):
                new = hit[0]
                checks["used"] += 1
                checks["correct"] += int(normalize(new) == normalize(a))
            tally(
                report, normalize(base) == normalize(a), normalize(new) == normalize(a)
            )
    return dict(start=start, paired=report, checks=checks)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
