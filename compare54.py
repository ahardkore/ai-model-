import sys, hashlib, json, re
from collections import Counter
from pathlib import Path
import geo54, geo32, route53
from benchmark09 import tally


def run(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "f928b8d86c99790c1c789f7a4b8e3311b77f4624eefa1c4e149cd7882462d610"
    ):
        raise ValueError("Reference mismatch")
    groups = {}
    data = json.loads(path.read_bytes())
    for mode in ("linked", "followup"):
        c = Counter()
        groups[mode] = c
        for code, r in data.items():
            if not r.get("capital") or not r.get("currency"):
                c["excluded"] += 1
                continue
            recent = []
            q = (
                "What currency is used in the country whose capital is "
                + r["capital"]
                + "?"
            )
            if mode == "followup":
                first = "What is the capital of " + r["name"] + "?"
                hit = route53.route(first)
                recent = [(first, hit[1])] if hit else []
                q = "What currency is used there?"

            def correct(hit):
                return bool(
                    hit
                    and set(re.findall(r"\(([A-Z]{3})\)", hit[1])) == set(r["currency"])
                )

            old = route53.route(q)
            new = geo54.route(q, recent)
            c["attempts"] += bool(new)
            c["country"] += int(bool(new and f"Country: {code} ·" in new[1]))
            tally(c, correct(old), correct(new))
    return groups


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
