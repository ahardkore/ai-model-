from pathlib import Path
from fractions import Fraction
from collections import Counter
import sys, json, csv, hashlib, re
from benchmark09 import tally
import train67, math68, school70, roles71, word07, program10


def key(q):
    t, n = math68.parse(q)
    return tuple(t), tuple(n)


def run(folder, gsm):
    seen = set()
    report = {}
    for name in ["train", "asdiv"]:
        with (folder / (name + ".csv")).open() as f:
            seen.update(key(train67.restore(r)) for r in csv.DictReader(f))
    path = folder / "svamp.json"
    for name, rows, baseline in [
        (
            "svamp",
            [
                (r["Body"] + " " + r["Question"], Fraction(str(r["Answer"])))
                for r in json.loads(path.read_bytes())
            ],
            math68.predict,
        ),
        ("gsm", word07.records(gsm), program10.predict),
    ]:
        scores = {"trained": Counter(), "roles": Counter()}
        report[name] = scores
        for q, y in rows:
            if name == "svamp":
                if key(q) in seen:
                    report["excluded"] = report.get("excluded", 0) + 1
                    continue
                seen.add(key(q))
            old = baseline(q)
            trained = school70.predict(q)
            new = roles71.infer(q) or trained
            for k, x in [("trained", trained), ("roles", new)]:
                tally(scores[k], bool(old and old[0] == y), bool(x and x[0] == y))
    report["sha256"] = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (path, gsm)]
    return report


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
