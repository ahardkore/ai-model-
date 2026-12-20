from pathlib import Path
import sys, json
from collections import Counter
import train_adapt99, compare_adapt99, multiread99


def run(file, db, start, count):
    _, cases = train_adapt99.dataset(file, False)
    rows = []
    for q, refs, body in cases[start : start + count]:
        candidates = multiread99.read(q, multiread99.retrieve(db, "test", q))
        rows.append(
            [
                (
                    score,
                    conf,
                    reader,
                    *compare_adapt99.grade(hit, refs),
                    hit[-1][-1] == body,
                )
                for hit, score, conf, reader in candidates
            ]
        )
    return rows


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            )
        )
    )
