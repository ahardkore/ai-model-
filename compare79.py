from pathlib import Path
import csv, sys, json, hashlib, random, tempfile, sqlite3
from contextlib import closing
from collections import Counter
from benchmark09 import tally, normalize
import choice79, choice10, books


def data(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "b1a7fd02657a02f8f7127965a1a2947d9d6942cf2f02fb2f09382d491dc78478"
    ):
        raise ValueError("Unexpected SciQ snapshot")
    with path.open() as f:
        rows = list(csv.DictReader(f))
    paragraphs = list(
        dict.fromkeys(r["support"].strip() for r in rows if r["support"].strip())
    )
    cases = []
    seen = set()
    rng = random.Random(79)
    for row in rows:
        q = row["question"].strip()
        options = [
            row[k].strip()
            for k in ("correct_answer", "distractor1", "distractor2", "distractor3")
        ]
        if (
            not q
            or not all(options)
            or normalize(q) in seen
            or len(set(map(normalize, options))) != 4
        ):
            continue
        seen.add(normalize(q))
        answer = options[0]
        rng.shuffle(options)
        cases.append((q, options, options.index(answer), row["support"].strip()))
    rng.shuffle(cases)
    rng.shuffle(paragraphs)
    return paragraphs, cases


def run(path, skip, count):
    paragraphs, cases = data(path)
    c = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "lib.db"
        book = Path(tmp) / "sci.txt"
        book.write_text("\n\n".join(paragraphs))
        books.learn(db, "test", book)
        starts = {}
        offset = 0
        for p in paragraphs:
            starts[p] = offset
            offset += len(p) + 2
        offsets = {}
        offset = 0
        with closing(sqlite3.connect(db)) as con:
            for seq, chunk in con.execute(
                "select seq,body from book_text order by seq"
            ):
                offsets[seq] = offset
                offset += len(chunk)
        assert offset == len(book.read_text())
        for q, opts, y, ref in cases[skip : skip + count]:
            old = choice10.predict(q, opts)
            new, row, quote = choice79.select(db, "test", q, opts)
            tally(c, old == y, new == y)
            c["with_reference_correct" if ref else "without_reference_correct"] += int(
                new == y
            )
            if row:
                assert quote in row[-1]
                c["cited_correct"] += int(new == y)
                start = offsets[row[2]] + row[-1].index(quote)
                if (
                    ref
                    and starts[ref] <= start
                    and start + len(quote) <= starts[ref] + len(ref)
                ):
                    c["within_reference"] += 1
                    c["joint_within"] += int(new == y)
            c["reference_exists"] += int(bool(ref))
            c["cited"] += int(bool(row))
            c["exact_reference"] += int(bool(quote and quote == ref))
            c["joint"] += int(bool(quote and quote == ref and new == y))
    return dict(eligible=len(cases), paragraphs=len(paragraphs), skip=skip, results=c)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
