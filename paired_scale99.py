"""Measure biography coverage separately from the matched subset. No answer-based filtering."""

import datetime
import csv, json, sys, tempfile, hashlib
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant
import scale99, geo32


def run(file):
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "d038522110dbf1b3011bb70bf0405ef8cdb48d534ec5626c66ebfbe46fc873a1"
    ):
        raise ValueError("Unexpected input")
    stats = Counter()
    people = {}
    routes = Counter()
    with file.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            people.setdefault(row["bioguide"], row)
    with scale99.connect() as db, tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for ident, row in people.items():
            if not scale99.date(row["birthday"]):
                continue
            stats["reference"] += 1
            name = row["firstname"] + " " + row["lastname"]
            ids = [n for n in scale99.resolve(db, name) if n.startswith("Q")]
            if len(ids) != 1:
                continue
            stats["unique_name"] += 1
            q = f"On what date was {name} born?"
            with patch("rank_scale99.answer", return_value=None):
                _, a = app.ask(q, "off" + ident, "Local tools", "Default")
            route, b = app.ask(q, "on" + ident, "Local tools", "Default")
            routes[route] += 1
            refs = {
                row["birthday"],
                datetime.date.fromisoformat(row["birthday"])
                .strftime("%B %d, %Y")
                .replace(" 0", " "),
            }
            old = a.splitlines()[0] in refs
            new = b.splitlines()[0] in refs
            stats["atlas_correct"] += new and route == "Local atlas"
            stats["old"] += old
            stats["new"] += new
            stats["fixed"] += new and not old
            stats["lost"] += old and not new
    print(json.dumps(dict(stats=stats, routes=routes), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
