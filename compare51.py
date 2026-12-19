import json, sys
from pathlib import Path
from collections import Counter
import bridge50, bridge51, compare50, mobile20
from benchmark09 import normalize, tally


def run(path):
    net = mobile20.load()
    scores = {name: Counter() for name in ("titles", "linked")}
    for q, docs, gold, ref in compare50.cases(path):
        indices = bridge50.select(q, docs)
        old = bridge50.read(net, q, docs, indices)
        titles = bridge51.read(net, q, docs, indices)
        pair = bridge51.link(q, docs, indices)
        linked = bridge51.read(net, q, docs, indices, True) if pair else titles
        for name, value in [("titles", titles), ("linked", linked)]:
            c = scores[name]
            tally(
                c, normalize(old) == normalize(ref), normalize(value) == normalize(ref)
            )
            c["attempts"] += bool(value)
            c["correct_pair"] += int(
                set(indices) == gold and normalize(value) == normalize(ref)
            )
            c["links"] += int(bool(pair))
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
