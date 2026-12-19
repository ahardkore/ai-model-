import json, sys
from collections import Counter
from pathlib import Path
from benchmark09 import normalize, tally
import compare50, compare_docs52 as m, polar62, teacher11, mobile20


def run(path):
    engine = teacher11.load()
    net = mobile20.load()
    c = Counter()
    for q, docs, gold, ref in compare50.cases(path):
        ids = m.bridge50.select(q, docs)
        result = m.compare(q, docs, ids)
        pair = m.bridge51.link(q, docs, ids)
        old = (
            result[0]
            if result
            else (
                m.bridge51.focused(net, q, docs, pair)
                if pair
                else m.bridge50.read(net, q, docs, ids)
            )
        )
        new = old
        if polar62.polar(q):
            c["routed"] += 1
            answer = polar62.decide(engine, q, docs, ids)
            c["fallback"] += not answer
            new = answer or old
            c[ref + "_" + new if answer else "other"] += 1
        tally(c, normalize(old) == normalize(ref), normalize(new) == normalize(ref))
    return c


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
