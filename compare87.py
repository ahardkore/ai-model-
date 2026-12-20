"""Reuse the v26 numeric test parser but score complete chat calls instead of commands."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json, sys, itertools, hashlib
from assistant import Assistant
import compare26, natural87, reference86, science07


def run(source):
    with TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False), Path(d) / "chat.db"
        )
        count = itertools.count()
        convert = science07.convert

        def ask(solver, q):
            with patch("natural87.route", solver), patch("science07.convert", convert):
                return app.ask(
                    "What is " + q.replace(" to ", " in ") + "?",
                    str(next(count)),
                    "Local tools",
                    "Default",
                )[1]

        latest = natural87.route
        with patch("science07.convert", lambda q: ask(latest, q)):
            result = compare26.run(source, lambda q: ask(reference86.route, q))
        result["chat_calls"] = next(count)
        return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
