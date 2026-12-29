import sys, subprocess, json, hashlib, tempfile
from pathlib import Path
from geo32 import DATA

URL = "https://api.github.com/repos/mledoze/countries/contents/countries.json?ref=6c664e0cd98199a5b5073f3349a3e44bf5279fac"


def build(path):
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                URL,
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "a291e6fc38ff1f0dc847f2de226a26a4f841cb12f517d396300c7ec25fdc3f5d"
    ):
        raise ValueError("Source mismatch")
    data = json.loads(path.read_bytes())
    codes = {r["cca3"]: r["cca2"] for r in data}
    rows = {}
    for r in data:
        names = set(r["altSpellings"])
        name = r["name"]
        for item in [*name["native"].values(), *r["translations"].values()]:
            names.update(item.values())
        rows[r["cca2"]] = dict(
            name=name["common"],
            official=name["official"],
            alpha2=r["cca2"],
            alpha3=r["cca3"],
            region=r["region"],
            subregion=r["subregion"],
            languages=list(r["languages"].values()),
            capital=r["capital"],
            currency={k: v["name"] for k, v in r["currencies"].items()},
            aliases=sorted(names),
            borders=[codes[x] for x in r["borders"]],
        )
    DATA.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    print(len(rows))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "countries.json")
