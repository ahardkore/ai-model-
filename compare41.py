from collections import Counter
from pathlib import Path
import json
from benchmark09 import tally
import semantic41, evidence33


def run():
    scores = Counter()
    for ref, q, *_ in json.loads(
        (Path(__file__).parent / "releases/v0.22/exam.json").read_bytes()
    ):

        def ids(rows):
            return [int(label.split()[-1]) for label, _ in rows]

        a = ids(evidence33.manual(q))
        b = ids(semantic41.manual(q))
        tally(scores, ref in a[:1], ref in b[:1])
        scores["old_top4"] += int(ref in a)
        scores["new_top4"] += int(ref in b[:4])
        scores["pool"] += int(ref in b)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
