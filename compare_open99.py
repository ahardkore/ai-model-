"""General trivia, no generated templates or answer options."""

import tempfile, sys, json
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from compare89 import cases, Assistant, normalize
import bio99


def run(file):
    rows = cases(file)[700:]
    counts = Counter(
        total=len(rows),
        before=0,
        after=0,
        contains_before=0,
        contains_after=0,
        changed=0,
    )
    routes = Counter()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for i, (q, ref) in enumerate(rows):

            def ask(tag):
                return app.ask(q, tag + str(i), "Local tools", "Default")

            with patch("calendar99.answer", return_value=None), patch(
                "numerals99.answer", return_value=None
            ), patch("football99.answer", return_value=None), patch(
                "history99.answer", return_value=None
            ), patch(
                "prizes99.answer", side_effect=bio99.answer
            ):
                old = ask("old")[1]
            route, new = ask("new")
            routes[route] += 1
            counts["changed"] += old != new
            for key, value in [("before", old), ("after", new)]:
                counts[key] += normalize(value.splitlines()[0]) == normalize(ref)
                counts["contains_" + key] += (
                    f" {normalize(ref)} " in f" {normalize(value)} "
                )
    return dict(scores=counts, routes=routes)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
