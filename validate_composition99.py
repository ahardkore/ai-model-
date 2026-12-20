"""Compare chamber-wide counts to FiveThirtyEight's distinct member affiliations."""

import hashlib, sys, csv, json, tempfile, re
from collections import defaultdict, Counter
from pathlib import Path
from assistant import Assistant
from validate_civic99 import ordinal


def run(file):
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "d038522110dbf1b3011bb70bf0405ef8cdb48d534ec5626c66ebfbe46fc873a1"
    ):
        raise ValueError("Unexpected dataset")
    groups = defaultdict(dict)
    with file.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            groups[int(row["congress"]), row["chamber"]].setdefault(
                row["bioguide"], row["party"]
            )
    result = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for n in range(80, 114):
            q = f"What was the party breakdown of the House and Senate during the {ordinal(n)} Congress?"
            route, answer = app.ask(q, str(n), "Local tools", "Default")
            assert route == "Congress"
            for chamber, line in zip(("house", "senate"), answer.splitlines()[:2]):
                assert line.lower().startswith(chamber + " · ")
                ref = Counter(groups[n, chamber].values())
                pred = dict(re.findall(r"(?: · |, )([^,:]+): (\d+)", line))
                a, b = int(pred.get("Democrat", 0)), int(pred.get("Republican", 0))
                x, y = ref["D"], ref["R"]
                stats = result[chamber]
                stats["total"] += 1
                stats["both_exact"] += (a, b) == (x, y)
                stats["within_two_each"] += max(abs(a - x), abs(b - y)) <= 2
                stats["larger_party_or_tie"] += ((a > b) - (a < b)) == (
                    (x > y) - (x < y)
                )
                stats["absolute_error_sum"] += abs(a - x) + abs(b - y)
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
