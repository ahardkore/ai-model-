"""Country comparisons through ordinary chat against a distinct reference snapshot."""

from pathlib import Path
from collections import Counter
from itertools import combinations
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys, hashlib, json, random
from assistant import Assistant
from benchmark09 import tally


def run(folder):
    report = {}
    rng = random.Random(99)
    with TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "chat.db",
        )
        for field, filename, digest, adj in [
            (
                "area",
                "surface-area-99",
                "a864c0d4d568211e77ce135928d8c2e53d4b26cf660ffb1407ba2ea914425f66",
                "larger",
            ),
            (
                "population",
                "population-99",
                "1bb8f27c245d9086c496fc25349a0245b67c17a7aeb1c25c80efd2081eb4825f",
                "more populous",
            ),
        ]:
            raw = (folder / filename).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(filename)
            rows = sorted(
                (r[field], r["country"])
                for r in json.loads(raw)
                if r[field] and r["country"]
            )
            near = [(a, b) for a, b in zip(rows, rows[1:]) if a[0] != b[0]]
            broad = rng.sample(
                [
                    (a, b)
                    for a, b in combinations(rows, 2)
                    if a[0] != b[0] and (a, b) not in near
                ],
                300,
            )
            for kind, pairs in [("random", broad), ("adjacent", near)]:
                c = Counter()
                report[field + "_" + kind] = c
                for i, (a, b) in enumerate(pairs):
                    yes = bool(rng.randrange(2))
                    first, second = (b, a) if yes else (a, b)
                    q = f"Is {first[1]} {adj} than {second[1]}?"

                    def ask(version):
                        result = app.ask(
                            q, f"{field}-{kind}-{i}-{version}", "Local tools", "Default"
                        )[1]
                        return result.split()[0].rstrip(".,").lower()

                    with patch("compare_facts99.route", return_value=None):
                        old = ask("old")
                    new = ask("new")
                    expected = "yes" if yes else "no"
                    tally(c, old == expected, new == expected)
                    c["unanswered"] += new not in ("yes", "no")
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
