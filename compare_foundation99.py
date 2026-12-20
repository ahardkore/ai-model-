"""End-to-end profile evaluation on fixed factual prompts, without scoring citations."""

import json, sys, tempfile
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from benchmark09 import tally
from train06 import normalize
import quality99, teacher11, fetch11, expand99
from assistant import Assistant


def run(path):
    scores = Counter()
    checks = Counter()
    routes = Counter()
    if not expand99.INDEX.exists():
        raise FileNotFoundError(expand99.INDEX)
    with tempfile.TemporaryDirectory() as tmp:
        app = Assistant(
            dict(
                index=False,
                profiles=json.loads(Path("settings.json").read_text())["profiles"],
                models={teacher11.NAME: str(fetch11.MODEL)},
                packs_db=Path(tmp) / "packs",
            ),
            Path(tmp) / "db",
        )
        app.load_engine(teacher11.NAME)
        try:
            for i, (q, a, _) in enumerate(quality99.facts(path)):

                def ask(prefix):
                    app.engine.reset()
                    route, value = app.ask(
                        q, prefix + str(i), teacher11.NAME, "Reference QA"
                    )
                    answer, sep, note = value.partition("\n\nReference consulted: ")
                    if sep:
                        assert "Evidence check:" in note
                    return route, normalize(answer) == normalize(a), note

                with patch("expand99.candidates", side_effect=lambda q, old: old):
                    _, before, _ = ask("base")
                route, after, note = ask("new")
                routes[route] += 1
                tally(scores, before, after)
                if note:
                    checks["consulted"] += 1
                    checks["scored_span"] += "question–span match" in note
                    checks["exact"] += after
        finally:
            app.engine.close()
    return dict(scores=scores, checks=checks, routes=routes)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
