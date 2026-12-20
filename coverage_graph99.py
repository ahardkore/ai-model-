"""Incremental coverage, not average chat accuracy: check only graph-triggered items in chat."""

from pathlib import Path
import json, tempfile, sys
from collections import Counter
from unittest.mock import patch
import graph99, compare89, lora99, compare_lora99
from assistant import Assistant


def run(folder):
    result = {}
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for kind, rows in [
            ("nq", lora99.cases(folder / "grove08", False)),
            ("trivia", compare89.cases(folder / "general89")),
        ]:
            c = result[kind] = Counter(
                total=len(rows), triggers=0, old_exact=0, new_exact=0
            )
            for i, (q, refs) in enumerate(rows):
                if not graph99.answer(q, app.packs):
                    continue
                c["triggers"] += 1

                def ask(tag):
                    route, answer = app.ask(
                        q, kind + str(i) + tag, "Local tools", "Default"
                    )
                    if route == "Knowledge graph":
                        c["routed"] += 1
                    return compare_lora99.grade(
                        answer.split("\n")[0],
                        refs if isinstance(refs, list) else [refs],
                    )[0]

                with patch("graph99.answer", return_value=None):
                    c["old_exact"] += ask("old")
                c["new_exact"] += ask("new")
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
