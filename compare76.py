from collections import Counter
from pathlib import Path
import json, sys
import compare50, compare_docs52 as m, links76, mobile20
from benchmark09 import normalize, tally


def run(path):
    result = {k: Counter() for k in ("pairs", "answers", "joint")}
    net = mobile20.load()
    for q, docs, gold, ref in compare50.cases(path):
        old = m.bridge50.select(q, docs)
        new = links76.pick(q, docs)

        def answer(ids):
            explicit = m.compare(q, docs, ids)
            if explicit:
                return explicit[0]
            pair = m.bridge51.link(q, docs, ids)
            return (
                m.bridge51.focused(net, q, docs, pair)
                if pair
                else m.bridge50.read(net, q, docs, ids)
            )

        a = answer(old)
        b = answer(new) if old != new else a
        pairs = [set(x) == gold for x in (old, new)]
        hits = [normalize(x) == normalize(ref) for x in (a, b)]
        tally(result["pairs"], *pairs)
        tally(result["answers"], *hits)
        tally(result["joint"], *(x and y for x, y in zip(pairs, hits)))
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
