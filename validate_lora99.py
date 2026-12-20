"""Paired scoring on fresh sessions through the actual Assistant.ask dispatch."""

from pathlib import Path
import json, tempfile, sys
from collections import Counter
from benchmark09 import tally
from assistant import Assistant
from compare89 import PROFILE
import qwen09, packs08, compare_lora99, related99


def run(folder, start, count):
    direct = Counter()
    stats = Counter()
    phrases = Counter()
    routes = Counter()
    quality = Counter()
    with tempfile.TemporaryDirectory() as d:
        packs = Path(d) / "packs.db"
        with packs08.connect(packs) as db:
            packs08.install(db, "nq")
        profiles = json.loads(Path("settings.json").read_text())["profiles"]
        assert profiles["Reference QA"] == PROFILE
        profiles["Short"] = PROFILE
        app = Assistant(
            dict(
                index=False,
                models={qwen09.NAME: str(qwen09.QWEN)},
                packs_db=packs,
                profiles=profiles,
            ),
            Path(d) / "db",
        )
        app.load_engine(qwen09.NAME)
        try:
            for i, (q, refs) in enumerate(compare_lora99.sample(folder, start, count)):

                def ask(profile):
                    app.engine.reset()
                    route, text = app.ask(q, profile + str(i), qwen09.NAME, profile)
                    if route == "Reference QA · " + qwen09.NAME:
                        marker = (
                            "\n\nRelated example · "
                            if "\n\nRelated example · " in text
                            else "\n\nReference consulted: "
                        )
                        text, sep, _ = text.rpartition(marker)
                        assert sep
                        route = marker.strip()
                    return route, compare_lora99.grade(text, refs)

                _, a = ask("Short")
                route, b = ask("Reference QA")
                with packs08.connect(packs) as db:
                    row = related99.lookup(db, q)
                retrieved = compare_lora99.grade(row[1] if row else "", refs)
                tally(direct, retrieved[0], b[0])
                routes[route] += 1
                quality[route] += b[0]
                tally(stats, a[0], b[0])
                tally(phrases, a[1], b[1])
        finally:
            app.engine.close()
    return dict(
        start=start,
        direct_to_hybrid=direct,
        exact=stats,
        contains=phrases,
        routes=routes,
        correct_by_route=quality,
    )


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
