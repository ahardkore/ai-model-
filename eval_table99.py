from collections import Counter
from pathlib import Path
import json, sys
import train_table99 as data, tables99 as m, select65


def run(root):
    train = {p for p, _, _ in data.cases(root, "training")}
    seen = set()
    scores = Counter()
    operations = {}
    for p, q, refs in data.cases(root, "pristine-unseen-tables"):
        assert p not in train
        seen.add(p)
        scores["total"] += 1
        try:
            table = data.read(p)
        except (ValueError, data.csv.Error):
            scores["unparsed"] += 1
            continue
        candidates, x = m.plans(table, q)
        best = candidates[int(select65.predict(x, m.load()).argmax())]
        hits = [set(map(m.norm, c.values)) == refs for c in candidates]
        ok = set(map(m.norm, best.values)) == refs
        scores["correct"] += ok
        scores["reachable"] += any(hits)
        group = operations.setdefault(best.operation.split()[0], Counter())
        group["total"] += 1
        group["correct"] += ok
    return dict(tables=len(seen), scores=scores, selected=operations)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
