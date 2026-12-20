"""Two-hop currency by city name. Exclusions based on reference rows only."""

import tempfile, random, csv, re, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch
from validate_graph99 import checked
from assistant import Assistant
import geo32, scale99


def run(folder, offset):
    with checked(
        folder / "codes99",
        "6ac69f958124c8233e0f500a6a28408ac955d59b49a4ef28bcfe2fe222a72134",
    ).open() as f:
        codes = {
            r["ISO3166-1-Alpha-2"]: r["ISO4217-currency_alphabetic_code"]
            for r in csv.DictReader(f)
        }
    names = defaultdict(set)
    labels = {}
    stats = Counter()
    routes = Counter()
    with checked(
        folder / "openair99",
        "9387cdb38df5bd664da823f8ccb69fdd9b33a1888f5b7cca09c34a3cd9ff59f9",
    ).open() as f:
        for row in csv.reader(f):
            if row[12] != "airport" or not row[2].strip():
                continue
            c = geo32.resolve(row[3])
            k = geo32.key(row[2])
            labels[k] = row[2]
            names[k].add(c["alpha2"] if c else "")
    valid = [
        k
        for k, v in names.items()
        if k and len(v) == 1 and re.fullmatch("[A-Z]{3}", codes.get(next(iter(v)), ""))
    ]
    stats["names"] = len(names)
    stats["reference"] = len(valid)
    with scale99.connect() as db, tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        remaining = set(valid)
        for n in range(offset + 1):
            sample = random.Random(100 + n).sample(sorted(remaining), 1000)
            remaining.difference_update(sample)
        for i, k in enumerate(sample):
            name = labels[k]
            target = codes[next(iter(names[k]))]
            q = f"What currency code is used in {name}?"
            unique = (
                len([x for x in scale99.resolve(db, name) if x.startswith("geo:")]) == 1
            )
            with patch("rank_scale99.answer", return_value=None):
                _, a = app.ask(q, "off" + str(i), "Local tools", "Default")
            route, b = app.ask(q, "on" + str(i), "Local tools", "Default")
            routes[route] += 1
            old = a.splitlines()[0] == target
            new = b.splitlines()[0] == target
            stats["aliases"] += "alternate names" in b
            stats["aliases_correct"] += new and "alternate names" in b
            stats["municipality"] += "municipality for" in b
            stats["municipality_correct"] += new and "municipality for" in b
            stats["total"] += 1
            stats["old"] += old
            stats["new"] += new
            stats["lost"] += old and not new
            stats["fixed"] += new and not old
            stats["unique"] += unique
            stats["unique_correct"] += unique and new
            stats["atlas_correct"] += route == "Local atlas" and new
    print(json.dumps(dict(stats=stats, routes=routes), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]), int(sys.argv[2]))
