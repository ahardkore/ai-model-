"""Paired Assistant chat; identical routing except for the atlas. No supplied entity IDs."""

import tempfile, sys, json, hashlib
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant
from validate_plan99 import grade
import train_plan99


def cases(folder, split):
    if split == "mintaka":
        raw = (folder / "mint100").read_bytes()
        assert (
            hashlib.sha256(raw).hexdigest()
            == "d2c94a7363d6374c67dacec3bd0ff26ab47c974d9fc5d85de91b555a89163221"
        )
        for row in json.loads(raw):
            yield row["question"], [str(row["answer"]["mention"])]
    else:
        for row in train_plan99.read(folder, split):
            yield row["qText"], row["answers"]


def run(folder, split):
    stats = Counter()
    routes = Counter()
    errors = Counter()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for i, (q, refs) in enumerate(cases(folder, split)):
            with patch("rank_scale99.answer", return_value=None):
                before, old = app.ask(q, "off" + str(i), "Local tools", "Default")
            route, new = app.ask(q, "on" + str(i), "Local tools", "Default")
            a = grade(old, refs)[0]
            b = grade(new, refs)[0]
            stats["total"] += 1
            stats["old"] += a
            stats["new"] += b
            stats["fixed"] += b and not a
            stats["lost"] += a and not b
            routes[route] += 1
            if route == "Local atlas":
                stats["atlas_correct"] += b
                if not b:
                    errors[
                        (
                            new.split("\n")[1].split(" → ")[1]
                            if " → " in new.split("\n")[1]
                            else "excerpt"
                        )
                    ] += 1
    print(
        json.dumps(
            dict(split=split, exact=stats, routes=routes, atlas_errors=errors), indent=2
        )
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
