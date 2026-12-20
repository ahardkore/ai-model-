"""Paired ordinary chat, with and without the final offline lookup."""

from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from collections import Counter
import csv, json, sys, re, hashlib, random
from assistant import Assistant
import reference85, geo32
from benchmark09 import tally


def cases(folder):
    for name, digest in [
        ("books85", "4d21d0e0433128657c752e3a3d0405ac0ec11675d6c70c64cb0abf4ab1acb76a"),
        (
            "elements85",
            "e34d5ea4c20c3fd5c51cef52360d1527e4fbdcaebc141f3b74f4dabd3d910638",
        ),
    ]:
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    for row in json.loads((folder / "elements85").read_bytes())["elements"]:
        if row["number"] <= 118:
            yield "atomic number", f"What is the atomic number of {row['name']}?", str(
                row["number"]
            )
            yield "symbol", f"What is the chemical symbol for {row['name']}?", row[
                "symbol"
            ]
    with (folder / "books85").open() as f:
        seen = set()
        counts = Counter()
        for r in csv.DictReader(f):
            title = r["original_title"]
            author = r["authors"].split(",")[0]
            year = r["original_publication_year"]
            if (
                not year
                or not title
                or not r["language_code"].startswith("en")
                or geo32.key(title) in seen
            ):
                continue
            group = "before 1900" if float(year) < 1900 else "1900 onward"
            if counts[group] >= 300:
                continue
            counts[group] += 1
            seen.add(geo32.key(title))
            yield group, f"Who wrote {title}?", author
    rng = random.Random(85)
    for _ in range(100):
        a = rng.randrange(1, 100)
        b = rng.randrange(1, 10000) * 100
        yield "percent", f"What is {a} percent of {b}?", str(a * b // 100)


def run(folder):
    report = {}
    with TemporaryDirectory() as d:
        app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
        for i, (group, q, expected) in enumerate(cases(folder)):

            def ask(s):
                route, v = app.ask(q, s + str(i), "Local tools", "Default")
                if group == "symbol":
                    return bool(re.search(r"(?<!\w)" + expected + r"(?!\w)", v))
                if group == "atomic number":
                    return re.findall(r"\d+", v)[:1] == [expected]
                if group == "percent":
                    return v == expected
                return geo32.key(v.split(" [")[0]) == geo32.key(expected)

            with patch("natural87.route", return_value=None):
                old = ask("a")
            with patch("natural87.route", reference85.route):
                tally(report.setdefault(group, Counter()), old, ask("b"))
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
