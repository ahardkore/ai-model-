from pathlib import Path
from collections import Counter
import json, sys, program10, word07, scale69
from benchmark09 import tally


def run(path):
    out = Counter()
    for q, y in word07.records(path):
        old = program10.predict(q)
        new = scale69.scale(q) if not program10.solve(q) else None
        new = new or old
        tally(out, bool(old and old[0] == y), bool(new and new[0] == y))
        out["changed"] += int(old != new)
    return out


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
