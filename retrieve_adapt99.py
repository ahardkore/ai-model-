from pathlib import Path
import sys, json
from collections import Counter
import numpy as np
import paragraph83, hybrid92, train_adapt99, cross74, rank93


def run(file, path, start, count):
    _, cases = train_adapt99.dataset(file, False)
    c = Counter()
    for q, refs, body in cases[start : start + count]:
        lex = paragraph83.candidates(path, "test", q)
        dense = hybrid92.dense(path, "test", q)
        sem = [r for r, _ in dense]
        rows, x = rank93.features(q, lex, dense)
        pred = rank93.select65.predict(x, rank93.load())
        ordered = [rows[i] for i in np.argsort(-pred)]
        pool = list(dict.fromkeys(lex[:8] + sem[:8] + ordered[:6]))
        scores = cross74.scores(q, [r[-1] for r in pool])
        c["total"] += 1
        for tag, group in [
            ("lex", lex),
            ("semantic", sem),
            ("learned", ordered),
            ("pool", pool),
        ]:
            c[tag + "_first"] += bool(group and group[0][-1] == body)
            c[tag + "_available"] += any(r[-1] == body for r in group)
        for weight in [0, 0.25, 0.5, 1, 2]:

            def score(i):
                return scores[i] + weight * pred[rows.index(pool[i])]

            order = sorted(range(len(pool)), key=score, reverse=True)
            c[f"blend_{weight}_top1"] += pool[order[0]][-1] == body
            c[f"blend_{weight}_top3"] += any(pool[i][-1] == body for i in order[:3])
    return c


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
