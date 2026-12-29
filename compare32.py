"""Exact normalized capital-set agreement on English and local names."""

from pathlib import Path
import hashlib, sys, json, subprocess
from collections import Counter
import geo32, reasoning
from benchmark09 import tally

URL = "https://api.github.com/repos/annexare/Countries/contents/dist/countries.min.json?ref=f7857a825bb08e45604e3761e506cc8c0a93f4d2"


def run(path):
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
        != "f928b8d86c99790c1c789f7a4b8e3311b77f4624eefa1c4e149cd7882462d610"
    ):
        raise ValueError("Reference mismatch")
    groups = {}
    data = json.loads(path.read_bytes())
    for field in ("name", "native"):
        c = Counter()
        groups[field] = c
        for row in data.values():
            if not row.get("capital") or not row.get(field):
                c["missing_reference"] += 1
                continue
            q = f"what is the capital of {row[field].casefold()}"
            gold = geo32.key(row["capital"])
            old = reasoning.facts(q)
            new = geo32.lookup(q)
            c["attempts"] += int(bool(new))
            c["old_attempts"] += int(bool(old))
            tally(
                c, geo32.key(old or "") == gold, [geo32.key(v) for v in new] == [gold]
            )
    return dict(
        groups=groups, atlas=hashlib.sha256(geo32.DATA.read_bytes()).hexdigest()
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
