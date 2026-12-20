"""Compile historical terms without contact information or external dependencies at runtime."""

from pathlib import Path
import hashlib, sys, yaml, gzip, json, re
from collections import Counter

ROOT = Path(__file__).parent / "releases/v0.99-civic"
HASHES = {
    "leghistorical": "b6ef36e1dae80227010a6844c53493fa4f66422c22a183fec9eadc2082ffb0f8",
    "legcurrent": "8663fa3c8d80e72ea75ab9d1deb281c0cbdacb2e1ed97586bd6bf45daf5a7aee",
    "exec": "a2ab6d1043f9fb77cffc6ffe97f87d774c7dbdd82bd22919b33e7dba7cba12df",
}


def records(folder, key):
    raw = (folder / key).read_bytes()
    if hashlib.sha256(raw).hexdigest() != HASHES[key]:
        raise ValueError(key)
    # Parse one member at a time to avoid holding the entire YAML syntax tree.
    for block in re.split(r"(?m)^- id:\s*\n", raw.decode())[1:]:
        yield yaml.load("- id:\n" + block, Loader=yaml.CSafeLoader)[0]


def names(r):
    n = r["name"]
    full = " ".join(n[k] for k in ("first", "middle", "last", "suffix") if n.get(k))
    aliases = [
        full,
        n["first"] + " " + n["last"],
        n.get("official_full"),
        r["id"].get("wikipedia"),
    ]
    if n.get("nickname"):
        aliases.append(n["nickname"] + " " + n["last"])
    if n.get("middle"):
        aliases.append(n["first"] + " " + n["middle"][0] + " " + n["last"])
    return list(dict.fromkeys(a for a in aliases if a))


def build(folder):
    data = {}
    counts = Counter()
    for file in HASHES:
        for person in records(folder, file):
            bid = person["id"].get("bioguide")
            if not bid:
                continue
            info = data.setdefault(
                bid,
                dict(names=[], birth=person.get("bio", {}).get("birthday"), terms=[]),
            )
            info["names"] = list(dict.fromkeys(info["names"] + names(person)))
            for term in person["terms"]:
                kind = term["type"]
                counts[kind] += 1
                for span in term.get("party_affiliations") or [term]:
                    info["terms"].append(
                        [
                            kind,
                            span["start"],
                            span["end"],
                            term.get("state", ""),
                            span.get("party", ""),
                            term.get("district"),
                        ]
                    )
    with (ROOT / "service.json.gz").open("wb") as f, gzip.GzipFile(
        fileobj=f, filename="", mode="wb", mtime=0
    ) as z:
        z.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    print(len(data), counts)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
