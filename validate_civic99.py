"""Measure complete delegation sets and reverse lookups in fresh chat sessions."""

import json, hashlib, csv, re, sys, tempfile
from collections import defaultdict, Counter
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant
import civic99, travel99
from benchmark09 import tally


def ordinal(n):
    return str(n) + (
        "th" if 10 < n % 100 < 14 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    )


def run(file):
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "d038522110dbf1b3011bb70bf0405ef8cdb48d534ec5626c66ebfbe46fc873a1"
    ):
        raise ValueError("Unexpected file")
    groups = defaultdict(set)
    members = {}
    out = defaultdict(Counter)
    with file.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = row["chamber"], row["state"], int(row["congress"])
            groups[key].add(row["bioguide"])
            members.setdefault(row["bioguide"], (key, row))
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )

        def pair(q):
            def ask(tag):
                return app.ask(q, tag + str(i), "Local tools", "Default")[1]

            with patch("civic99.answer", return_value=None):
                old = ask("old")
            return old, ask("new")

        for i, ((chamber, state, n), ids) in enumerate(groups.items()):
            place = travel99.states()[state]
            question = f"Who represented {place} in the US {chamber.title()} during the {ordinal(n)} Congress?"
            if chamber == "senate" and n % 2:
                question = f"Who were the US senators from {place} during the {ordinal(n)} Congress?"
            a, b = [set(re.findall(r"\[([A-Z]\d{6})\]", v)) for v in pair(question)]
            stats = out[chamber]
            tally(stats, a == ids, b == ids)
            stats["expected"] += len(ids)
            stats["matched"] += len(ids & b)
            stats["extra"] += len(b - ids)
        for i, ((chamber, state, n), r) in enumerate(
            members.values(), start=len(groups)
        ):
            name = " ".join(
                filter(
                    None,
                    [r[k] for k in ["firstname", "middlename", "lastname", "suffix"]],
                )
            )
            q = f"What state did {name} represent in the {chamber.title()} during the {ordinal(n)} Congress?"
            a, b = [v.split("\n")[0].strip() for v in pair(q)]
            ref = travel99.states()[state]
            tally(out["reverse"], a == ref, b == ref)
    return out


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
