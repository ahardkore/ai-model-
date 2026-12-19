"""Compare final answers with shared, cached passage inference per question."""

from collections import Counter
from functools import lru_cache
from pathlib import Path
import json
import rank42 as model, evidence33 as reader
from accuracy22 import norm
from benchmark09 import tally


def run():
    net = reader.mobile20.load()
    scores = Counter()
    for _, q, *refs in json.loads(
        (Path(__file__).parent / "releases/v0.22/exam.json").read_bytes()
    ):
        rows = reader.manual(q, limit=12)
        ranked = model.rank(q, rows)

        class Cached:
            scored = staticmethod(lru_cache(None)(net.scored))

        def hit(pool):
            result = reader.best(reader.evaluate(Cached, q, pool[:4]))
            return bool(result and norm(result[1]) in set(map(norm, refs)))

        tally(scores, hit(rows), hit(ranked))
    return scores


if __name__ == "__main__":
    print(json.dumps(dict(scores=run()), indent=2))
