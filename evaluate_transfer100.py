import json, sys, tempfile
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from compare_lora99 import sample
from train06 import normalize
from assistant import Assistant
import transfer100


def run(folder, path, start, n):
    stats = Counter()
    cuts = Counter()
    pick = transfer100.pick
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=path), Path(d) / "db"
        )
        for i, (q, answers) in enumerate(sample(folder, start, n)):
            refs = {normalize(a) for a in answers if normalize(a)}

            def observe(db, text):
                hit = pick(db, text)
                if hit:
                    for c in [-100, -1, 0, 1, 1.5, 2, 2.5, 3, 4]:
                        if hit[2] >= c:
                            cuts[str(c) + "_returned"] += 1
                            cuts[str(c) + "_correct"] += normalize(hit[0]) in refs
                return hit

            with patch("transfer100.answer", return_value=None):
                _, a = app.ask(q, "off" + str(i), "Local tools", "Default")
            with patch("transfer100.pick", side_effect=observe):
                route, b = app.ask(q, "on" + str(i), "Local tools", "Default")
            old = normalize(a.split("\n")[0]) in refs
            new = normalize(b.split("\n")[0]) in refs
            stats["total"] += 1
            stats["old"] += old
            stats["new"] += new
            stats["fixed"] += new and not old
            stats["lost"] += old and not new
            stats["transfers"] += route == "Semantic transfer"
    print(json.dumps(dict(start=start, stats=stats, thresholds=cuts), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
