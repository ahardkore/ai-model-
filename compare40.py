"""Compare positional substitution policies. Oracle is diagnostic only."""

from collections import Counter
from pathlib import Path
from benchmark09 import tally
import arithmetic40 as m, word07, json, sys


def run(path):
    results = {k: Counter() for k in ("broad", "integer", "either_oracle")}
    for q, y in word07.records(path):
        old = m.program10.predict(q)
        transfer = m.transfer(q)
        broad = m.program10.solve(q) or transfer or old
        integer = old if old and old[0].denominator == 1 else transfer or old
        oracle = old if old and old[0] == y else broad
        for scores, b in zip(results.values(), (broad, integer, oracle)):
            tally(scores, bool(old and old[0] == y), bool(b and b[0] == y))
            scores["attempts"] += int(bool(b))
            scores["old_attempts"] += int(bool(old))
    return results


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
