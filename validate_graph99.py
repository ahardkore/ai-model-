"""Paired ordinary chat tests; the evaluator reads alternate snapshots only."""

from pathlib import Path
import csv, json, hashlib, re, sys, tempfile, random
from collections import Counter, defaultdict
from unittest.mock import patch
from assistant import Assistant
from benchmark09 import tally
import graph99, geo32


def checked(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(path)
    return path


def cases(folder, audit):
    with checked(
        folder / "oldsp",
        "a4d79622abaec0ccae95fc078e30338ad0d7aa6e0a070c5fc94302301957635e",
    ).open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            for field, key in [
                ("sector", "GICS Sector"),
                ("headquarters", "Headquarters Location"),
            ]:
                yield field, f"What is the {field} of the company with ticker {r['Symbol']}?", {
                    r[key]
                }, 2
    countries = json.loads(
        checked(
            Path("countries.json"),
            "9a87d275e27ff0a2e7c77de74e08fe6991bb080ab7dc3a9b88cfd45691e65ed1",
        ).read_text()
    )
    caps = {name: cap for name, cap in countries.values()}
    aliases = {
        "United States of America": "US",
        "Scotland": "GB",
        "Northern Ireland": "GB",
        "Czech Republic": "CZ",
        "East Timor": "TL",
        "Republic of Macedonia": "MK",
        "Turkey": "TR",
        "Guadeloupe Island": "GP",
        "Trinidad": "TT",
        "People's Republic of China": "CN",
    }
    caps.update(
        {k: countries[code][1] for k, code in aliases.items() if code in countries}
    )
    with checked(
        folder / "codes99",
        "6ac69f958124c8233e0f500a6a28408ac955d59b49a4ef28bcfe2fe222a72134",
    ).open(encoding="utf8") as f:
        iso = {
            r["ISO3166-1-Alpha-2"]: r["ISO4217-currency_alphabetic_code"]
            for r in csv.DictReader(f)
        }
    names = {name: code for code, (name, _) in countries.items()}
    names.update(aliases)

    def currency(country):
        value = iso.get(names.get(country), "")
        if re.fullmatch("[A-Z]{3}", value):
            return value

    with checked(
        folder / "openair99",
        "9387cdb38df5bd664da823f8ccb69fdd9b33a1888f5b7cca09c34a3cd9ff59f9",
    ).open(encoding="utf8") as f:
        rows = [
            r
            for r in csv.reader(f)
            if r[12] == "airport" and re.fullmatch("[A-Z]{3}", r[4])
        ]
    random.Random(3999).shuffle(rows)
    for r in rows[:1000]:
        if r[3] not in caps:
            audit["airport_missing_reference"] += 1
            continue
        yield "airport", f"What is the capital of the country of airport {r[4]}?", {
            caps[r[3]]
        }, 2
    for r in rows[1000:2000]:
        value = currency(r[3])
        if not value:
            audit["airport_missing_currency"] += 1
            continue
        yield "airport_currency", f"What is the currency code of the country containing airport {r[4]}?", {
            value
        }, 2
    groups = defaultdict(dict)
    codes = defaultdict(dict)
    with checked(
        folder / "nobel",
        "4a82ce9250e0f7fea1fa1df63f8bf793b053f61e13acc7536b66f65342af616a",
    ).open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            country = r["birth_country"].split("(")[-1].rstrip(")")
            groups[r["prize_year"], r["category"]][r["laureate_id"]] = caps.get(country)
            codes[r["prize_year"], r["category"]][r["laureate_id"]] = currency(country)
    for (year, cat), people in codes.items():
        if not all(people.values()):
            audit["award_missing_currency"] += 1
            continue
        yield "award_currency", f"What is the currency code of the birth country of the winners of the {year} Nobel Prize in {cat}?", set(
            people.values()
        ), 3
    for (year, cat), people in groups.items():
        if not all(people.values()):
            audit["award_missing_reference"] += 1
            continue
        yield (
            "shared_award" if len(people) > 1 else "single_award"
        ), f"What is the capital of the birth country of the winners of the {year} Nobel Prize in {cat}?", set(
            people.values()
        ), 3


def run(folder):
    audit = Counter()
    stats = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for i, (key, q, refs, hops) in enumerate(cases(folder, audit)):

            def ask(tag):
                route, text = app.ask(q, tag + str(i), "Local tools", "Default")
                if route == "Knowledge graph":
                    stats[key]["routed"] += 1
                    if (
                        len(
                            [
                                line
                                for line in text.splitlines()[1:]
                                if " → " in line and line.endswith("]")
                            ]
                        )
                        >= hops
                    ):
                        stats[key]["cited"] += 1
                values = set(text.split("\n")[0].split("; "))
                if tag == "on" and key in ("single_award", "shared_award", "airport"):

                    def names(items):
                        return {
                            geo32.key(x).replace("washington d c", "washington")
                            for x in items
                        }

                    stats[key]["normalized"] += names(values) == names(refs)
                return values == refs

            with patch("graph99.answer", return_value=None):
                old = ask("off")
            tally(stats[key], old, ask("on"))
    g = graph99.builtin()
    return dict(
        nodes=len(g.labels),
        relations=len(g.relations),
        edges=sum(len(v) for (n, r), v in g.links.items() if not r.startswith("^")),
        skips=audit,
        paired=stats,
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
