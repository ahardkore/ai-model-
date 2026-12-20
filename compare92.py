from pathlib import Path
import sys, json
from collections import Counter
import hybrid92, paragraph83, books, compare79


def run(source, folder, start, count):
    paras, cases = compare79.data(source)
    folder.mkdir(exist_ok=True)
    db = folder / "bench.db"
    file = folder / "lib.txt"
    file.write_text("\n\n".join(paras))
    books.learn(db, "test", file)
    hybrid92.build(db, "test")
    c = Counter()
    for q, _, _, ref in cases[start : start + count]:
        c["total"] += 1
        if not ref:
            continue
        c["supported"] += 1
        lex = paragraph83.candidates(db, "test", q)
        dense = hybrid92.dense(db, "test", q)
        for key, rows in [
            ("lex", lex),
            ("dense", [r for r, _ in dense]),
            ("combined", hybrid92.fuse(lex, dense)),
        ]:
            for k in (1, 3, 10):
                c[f"{key}_{k}"] += int(any(row[-1] == ref for row in rows[:k]))
    return dict(start=start, scores=c)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
