from collections import Counter
from pathlib import Path
import json
import rank42, evidence33 as reader
from accuracy22 import norm
from benchmark09 import tally


def run():
    net = reader.mobile20.load()
    scores = Counter()
    details = []
    for ref, q, *refs in json.loads(
        (Path(__file__).parent / "releases/v0.22/exam.json").read_bytes()
    ):
        rows = rank42.manual(q)[:4]
        candidates = reader.evaluate(net, q, rows)
        old = reader.best(candidates)

        def correct(value):
            return norm(value) in set(map(norm, refs))

        combined = "\n\n".join(text for _, text in rows)
        new = net.select(combined, q)[0]
        new = new if any(new in body for _, body in rows) else ""
        tally(scores, correct(old[1]), correct(new))
        scores["attempts"] += bool(new)
        scores["any_candidate"] += any(correct(c[1]) for c in candidates)
        details.append(
            dict(
                ref=ref,
                expected=refs,
                selected=old[4],
                candidates=[(c[3], c[1], round(c[0], 2)) for c in candidates],
                joint=new,
                old_hit=correct(old[1]),
                joint_hit=correct(new),
            )
        )
    return dict(scores=scores, details=details)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
