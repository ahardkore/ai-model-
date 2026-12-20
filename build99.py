"""Extract numeric fields from pinned snapshots; see release notes for attribution."""

import csv, json, sys, hashlib
from pathlib import Path


def build(folder):
    for name, digest in [
        ("un99", "3d4e9a9fda6a39c12e67f6bb90e33c71c069c3c73758064c90a0950ca2a5d8f7"),
        (
            "planets99",
            "4224790f1769ccf2a167ef9441ba82b070d74c30d4c6e8a6809272615eafa430",
        ),
        ("peaks99", "b640370342174a3623dac4d4243eb35c11c888c4f200eadefef683bce6f4885a"),
        (
            "countries.json",
            "a291e6fc38ff1f0dc847f2de226a26a4f841cb12f517d396300c7ec25fdc3f5d",
        ),
    ]:
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    out = Path(__file__).parent / "releases/v0.99"
    with (folder / "planets99").open() as f:
        planets = {
            r["planet"]: {
                k: float(r[k])
                for k in (
                    "diameter",
                    "mass",
                    "distance_from_sun",
                    "mean_temperature",
                    "orbital_period",
                    "density",
                )
            }
            for r in csv.DictReader(f)
            if r["planet"] != "Pluto"
        }
    with (folder / "peaks99").open() as f:
        peaks = {
            r["Mountain"].split(" / ")[0]: int(r["Height (m)"])
            for r in csv.DictReader(f)
            if int(r["Rank"]) <= 109
        }
    ids = sorted(
        r["cca3"]
        for r in json.loads((folder / "countries.json").read_bytes())
        if r["independent"]
    )
    with (folder / "un99").open() as f:
        forecasts = {
            r["country_code"]: round(float(r["2025"]) * 1000)
            for r in csv.DictReader(f, delimiter="\t")
        }
    un = {
        r["cca3"]: forecasts[r["ccn3"].lstrip("0")]
        for r in json.loads((folder / "countries.json").read_bytes())
        if r["ccn3"].lstrip("0") in forecasts
    }
    for name, rows in [
        ("un", un),
        ("planets", planets),
        ("peaks", peaks),
        ("countries", ids),
    ]:
        print(name, len(rows))
        (out / (name + ".json")).write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
