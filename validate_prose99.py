import sys, json, tempfile, hashlib
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from assistant import Assistant
import pilot_prose99 as prose99
from train06 import normalize


def run(path, start, n):
    raw = path.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f15567f38099f3615f5b8a685c0aef449c11ad90d3da3735e8d1b98115b40616"
    )
    stats = Counter()
    bins = Counter()
    search = prose99.search
    with tempfile.TemporaryDirectory() as tmp:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(tmp) / "packs"),
            Path(tmp) / "db",
        )
        for i, line in enumerate(raw.splitlines()[start : start + n]):
            row = json.loads(line)
            q = row["question"]
            refs = {normalize(a) for a in row["answer"] if normalize(a)}

            def measure(text):
                rows, score, hit = search(text)
                stats["searched"] += 1

                def contains(r):
                    return any(
                        " " + a + " " in " " + normalize(r[-1]) + " " for a in refs
                    )

                stats["pool"] += any(map(contains, rows))
                stats["prior_sources"] += any(
                    contains(r)
                    for r in rows
                    if not r[2].startswith("Wikipedia contributors")
                )
                stats["top"] += bool(rows and contains(rows[0]))
                if hit:
                    for cut in [-100, 0, 3, 5, 7, 9]:
                        if score >= cut:
                            bins[str(cut) + "_returned"] += 1
                            bins[str(cut) + "_exact"] += normalize(hit[0]) in refs
                return rows, score, hit

            with patch("pilot_prose99.answer", return_value=None):
                _, a = app.ask(q, "off" + str(i), "Local tools", "Default")
            with patch("pilot_prose99.search", side_effect=measure):
                route, b = app.ask(q, "on" + str(i), "Local tools", "Default")
            old = normalize(a.splitlines()[0]) in refs
            new = normalize(b.splitlines()[0]) in refs
            stats["total"] += 1
            stats["old"] += old
            stats["new"] += new
            stats["fixed"] += new and not old
            stats["lost"] += old and not new
            stats["extracts"] += route == "Reference extract"
    print(json.dumps(dict(start=start, stats=stats, thresholds=bins), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]))
