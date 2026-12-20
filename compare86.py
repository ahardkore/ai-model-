"""External catalog and unedited trivia questions, separate from source lookups."""

import hashlib, json, sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from assistant import Assistant
from benchmark09 import tally
import geo32, reference85
import reference86


def questions(folder):
    for filename, sha in [
        ("best86", "ec4caeebf8d87f44dc3d183a9f8e8c861dd5ef00c9ac10bafbc46ae78223e201"),
        (
            "trivia86",
            "325107fce93c9ad084b2e1edf5a47eadc2b4be5e9e8d3a2f7f41b572a368f41d",
        ),
    ]:
        raw = (folder / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError(filename)
        for row in json.loads(raw):
            if filename == "best86":
                yield "best100", "Who wrote " + row["title"] + "?", row["author"]
            elif row["question"].casefold().startswith("who wrote "):
                yield "trivia", row["question"], row["answer"]


def audit(folder, latest):
    report = {}
    with TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False), Path(d) / "chat.db"
        )
        for i, (group, q, target) in enumerate(questions(folder)):
            c = report.setdefault(group, Counter())
            hits = []
            for j, solver in enumerate((lambda text: None, reference85.route, latest)):
                with patch("natural87.route", solver):
                    route, answer = app.ask(q, f"{i}.{j}", "Local tools", "Default")
                hits.append(geo32.key(answer.split(" [")[0]) == geo32.key(target))
                if j == 2:
                    c[
                        "single_attribution"
                    ] += route == "Literature" and not answer.startswith("Multiple")
            c["original"] += hits[0]
            tally(c, *hits[1:])
    return report


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]), reference86.route), indent=2))
