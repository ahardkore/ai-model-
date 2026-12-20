"""Capture the actual direct suggestion during each Assistant.ask call."""

import json, sys, tempfile
from collections import Counter
from unittest.mock import patch
from pathlib import Path
import blend99, packs08, compare_lora99
from assistant import Assistant
from benchmark09 import tally


def run(folder, start, count):
    import inspect

    if "blend99.answer" not in inspect.getsource(Assistant.ask):
        raise RuntimeError(
            "Rejected experiment: see releases/v0.99-blend/README.md for the temporary patch"
        )
    exact = Counter()
    stats = Counter()
    routes = Counter()
    correct = Counter()
    with tempfile.TemporaryDirectory() as d:
        packs = Path(d) / "packs"
        with packs08.connect(packs) as db:
            packs08.install(db, "nq")
        app = Assistant(
            dict(index=False, packs_db=packs, profiles={"Reference QA": ""}),
            Path(d) / "chat",
        )
        lookup = blend99.example
        for i, (q, refs) in enumerate(compare_lora99.sample(folder, start, count)):
            seen = []

            def capture(path, text):
                seen.append(lookup(path, text))
                return seen[-1]

            with patch("blend99.example", side_effect=capture):
                route, text = app.ask(q, str(i), "Local tools", "Reference QA")
            row = seen[0] if seen else lookup(packs, q)
            if route == "Reference QA · Local tools":
                text, source = text.split("\n\n", 1)
                route = source.split(" · ")[0]
            a, _, f = compare_lora99.grade(row[1] if row else "", refs)
            b, _, g = compare_lora99.grade(text, refs)
            routes[route] += 1
            correct[route] += b
            tally(exact, a, b)
            stats["direct_f1"] += f
            stats["chat_f1"] += g
    return dict(
        start=start, direct_to_chat=exact, stats=stats, routes=routes, correct=correct
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), *map(int, sys.argv[2:])), indent=2))
