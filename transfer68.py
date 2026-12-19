from collections import Counter
from pathlib import Path
import json, sys, hashlib
from benchmark09 import tally
import word07, program10, math68


def run(path):
    scores = Counter()
    for q, y in word07.records(path):
        a = program10.predict(q)
        b = math68.predict(q)
        tally(scores, bool(a and a[0] == y), bool(b and b[0] == y))
    return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), results=scores)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
