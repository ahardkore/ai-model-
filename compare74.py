"""Measure both readers on the same book, reusing identical MobileBERT calls."""

from functools import lru_cache
from unittest.mock import patch
from pathlib import Path
import json, sys, time
import compare73, books, book73, deep74, mobile20


def run(path, count, mode):
    original = book73.choose
    candidates = books.candidates
    net = mobile20.load()
    cached = lru_cache(16)(net.scored)
    times = []

    def pair(db, session, q):
        old = candidates(db, session, q)
        start = time.perf_counter()
        ranked = deep74.shortlist(q, candidates(db, session, q, expanded=True))
        new = deep74.choose(q, ranked, net)
        times.append(time.perf_counter() - start)
        return original(q, old), new, ranked

    with patch.object(net, "scored", cached):
        result = compare73.run(path, count, mode, pair=pair)
    result["mean_seconds"] = sum(times) / len(times)
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]), indent=2))
