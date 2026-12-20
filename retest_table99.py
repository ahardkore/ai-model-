from collections import Counter
from pathlib import Path
import csv, json, sys
import train_table99 as data, tables99 as m, table_chat99


def run(root):
    scores = Counter()
    for p, q, refs in data.cases(root, "pristine-unseen-tables"):
        scores["total"] += 1
        try:
            table = data.read(p)
            headers, rows = table
            if not all(headers) or len(set(map(table_chat99.fold, headers))) != len(
                headers
            ):
                continue
            plan = table_chat99.direct(table, q)
            if plan:
                scores["direct"] += 1
            elif len(headers) <= 24 and len(rows) <= 1000 and len(q) <= 500:
                plan = m.solve(table, q)
            if not plan:
                continue
            scores["answered"] += 1
            scores["correct"] += set(map(m.norm, plan.values)) == refs
        except (ValueError, csv.Error):
            continue
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
