"""Compare the same chat requests with and without the travel route."""

from pathlib import Path
from unittest.mock import patch
from collections import Counter
import csv, hashlib, sys, json, re, tempfile, random, statistics
import pyreadr
from assistant import Assistant
from benchmark09 import tally
import geo32, travel99


def questions(air, flights, n):
    if (
        hashlib.sha256(air.read_bytes()).hexdigest()
        != "9387cdb38df5bd664da823f8ccb69fdd9b33a1888f5b7cca09c34a3cd9ff59f9"
        or hashlib.sha256(flights.read_bytes()).hexdigest()
        != "30252b3d787e832c1f7c9cb5adf270ea595f54e5dcb1d96778463a58ff79e714"
    ):
        raise ValueError("Unexpected test input")
    data = pyreadr.read_r(str(flights))["flights"]
    for (a, b), miles in data.groupby(["origin", "dest"]).distance.median().items():
        yield "distance", f"How many miles from {a} to {b}?", float(miles)
    with air.open(encoding="utf8") as f:
        rows = [
            r
            for r in csv.reader(f)
            if r[12] == "airport"
            and re.fullmatch("[A-Z]{3}", r[4])
            and re.fullmatch("[A-Z]{4}", r[5])
        ]
    random.Random(2999).shuffle(rows)
    for r in rows[:n]:
        yield "ICAO", f"What is the ICAO code for {r[4]}?", r[5]
        yield "IATA", f"What is the IATA code for {r[5]}?", r[4]
        yield "country", f"Which country is {r[4]} airport in?", r[3]
    for r in [r for r in rows if r[2] and "/" in r[11]][:n]:
        yield "zone", f"What time zone is {r[2]}, {r[3]} in?", r[11]


def replication(air, flights, n):
    seen = Counter()
    for kind, q, ref in questions(air, flights, n + 1000):
        seen[kind] += 1
        if seen[kind] <= 1000:
            continue
        q = q.replace("What is the ICAO code for ", "ICAO for ").replace(
            "What is the IATA code for ", "What's the airport code for "
        )
        if kind == "country":
            q = "In which country is " + q.split()[3] + " airport located?"
        if kind == "zone":
            q = "Time zone of " + q[len("What time zone is ") : -4] + "?"
        yield kind, q, ref


def run(air, flights, n, source=questions):
    report = {}
    errors = []
    routes = Counter()
    raw = Counter()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(index=False, packs_db=Path(d) / "packs", profiles={"Default": ""}),
            Path(d) / "chat",
        )
        for i, (kind, q, ref) in enumerate(source(air, flights, n)):

            def score(tag):
                route, ans = app.ask(q, tag + str(i), "Local tools", "Default")
                val = ans.splitlines()[0] if ans else ""
                if tag == "new":
                    routes[route] += 1
                if kind == "distance":
                    m = re.match(r"([0-9.]+) miles\b", val)
                    if not m:
                        return False
                    err = abs(float(m[1]) / ref - 1)
                    if tag == "new":
                        errors.append(err)
                    return err <= 0.01
                if tag == "new":
                    raw[kind] += val == ref
                if kind == "country":
                    a, b = geo32.resolve(val), geo32.resolve(ref)
                    return val == ref or bool(a and b and a["alpha2"] == b["alpha2"])
                return val == ref

            with patch("travel99.route", return_value=None):
                old = score("old")
            new = score("new")
            tally(report.setdefault(kind, Counter()), int(old), int(new))
    return dict(
        scores=report,
        raw_exact=raw,
        routes=routes,
        distances_returned=len(errors),
        median_relative_error=statistics.median(errors) if errors else None,
        max_relative_error=max(errors, default=None),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]),
                Path(sys.argv[2]),
                int(sys.argv[3]),
                replication if sys.argv[4:] == ["replicate"] else questions,
            ),
            indent=2,
        )
    )
