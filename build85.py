"""Rebuild offline lookup tables from verified local data files."""

from pathlib import Path
import csv, hashlib, json, zipfile, re, sys, gzip
import geo32

OUT = Path(__file__).parent / "releases/v0.85"
FILES = {
    "gutenberg_metadata.rda": "e8f4cca2cbd64d68cde065c500e5e5bdaccaaca300ba11382c75342604213ccd",
    "countries.json": "a291e6fc38ff1f0dc847f2de226a26a4f841cb12f517d396300c7ec25fdc3f5d",
    "population.csv": "6d7c008acfdb28e920e268b10a15e64839d4308c3e24d767e84635e5a5e895f6",
    "wn85.zip": "cbda5ea6eef7f36a97a43d4a75f85e07fccbb4f23657d27b4ccbc93e2646ab59",
}


def save(name, data):
    print(name, len(data))
    (OUT / (name + ".json.gz")).write_bytes(
        gzip.compress(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
            mtime=0,
        )
    )


def build(root):
    import pyreadr, periodictable

    for f, digest in FILES.items():
        if hashlib.sha256((root / f).read_bytes()).hexdigest() != digest:
            raise ValueError(f)
    save("elements", [[e.name, e.symbol, e.number] for e in periodictable.elements])
    save(
        "areas",
        {
            r["cca3"]: r["area"]
            for r in json.loads((root / "countries.json").read_bytes())
            if r["area"]
        },
    )
    pop = {}
    with (root / "population.csv").open() as f:
        for _, code, year, value in list(csv.reader(f))[1:]:
            if year > pop.get(code, [""])[0]:
                pop[code] = [year, int(value)]
    save("population", pop)
    authors = {}
    short = {}
    df = pyreadr.read_r(str(root / "gutenberg_metadata.rda"))["gutenberg_metadata"]
    for r in df.dropna(subset=["title", "author"]).itertuples():
        if r.language != "en" or r.author in ("Various", "Anonymous", "Unknown"):
            continue
        name = re.sub(r" \([^)]*\)", "", r.author)
        surname, _, given = name.partition(", ")
        name = (given + " " + surname).strip()
        title = r.title.splitlines()[0]
        k = geo32.key(title)
        if not k:
            continue
        authors.setdefault(k, {}).setdefault(name, r.gutenberg_id)
        base = geo32.key(
            re.split(r"[:;]|, or,? |, [Vv]ol(?:ume)?\.? ", title, maxsplit=1, flags=re.I)[0]
        )
        if base and base != k:
            short.setdefault(base, {}).setdefault(name, r.gutenberg_id)
    save("titles", short | authors)
    with zipfile.ZipFile(root / "wn85.zip") as z:
        (OUT / "WORDNET-LICENSE").write_bytes(
            b"\n".join(
                line.rstrip() for line in z.read("wordnet/LICENSE").splitlines()
            ).rstrip()
            + b"\n"
        )
        defs = {}
        words = {}
        for line in z.read("wordnet/data.noun").decode().splitlines():
            if line[0].isdigit():
                defs[line[:8]] = line.split("| ", 1)[1].strip()
        for line in z.read("wordnet/index.noun").decode().splitlines():
            if line.startswith(" "):
                continue
            fields = line.split()
            words[fields[0].replace("_", " ")] = fields[-int(fields[2]) :][:2]
        save("nouns", [words, defs])


if __name__ == "__main__":
    build(Path(sys.argv[1]))
