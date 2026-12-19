"""Whole TXT import, no question annotations in the index. Verify cited offsets."""

import json, random, sys, hashlib, sqlite3, tempfile
from pathlib import Path
from collections import Counter
from contextlib import closing
from benchmark09 import tally
import books, book73, extract10, train06


def run(path, count, mode="first", *, pair=None):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9"
    ):
        raise ValueError("Unexpected development data")
    cases = list(train06.load(path))
    seed = 73 if mode == "first" else 74
    paras = list(dict.fromkeys(x[2] for x in cases))
    text = "\n\n".join(paras)
    starts = {}
    offset = 0
    for p in paras:
        starts[p] = offset
        offset += len(p) + 2
    scores = Counter()
    sources = Counter()
    joint = Counter()
    checks = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "book.db"
        book = Path(tmp) / "library.txt"
        book.write_text(text)
        books.learn(db, "test", book)
        with closing(sqlite3.connect(db)) as conn:
            chunks = [
                r[0] for r in conn.execute("select body from book_text order by seq")
            ]
        assert "".join(chunks) == text
        offsets = []
        offset = 0
        for c in chunks:
            offsets.append(offset)
            offset += len(c)
        if seed == 74:
            excluded = {x[2] for x in random.Random(73).sample(cases, 400)}
            cases = [x for x in cases if x[2] not in excluded]
        if mode != "compact":
            book73.mobile20.load()
        for _, _, gold, q, refs in random.Random(seed).sample(cases, count):
            if pair:
                old, new, ranked = pair(db, "test", q)
                for limit in (1, 2, 6):
                    checks[f"available_{limit}"] += int(
                        any(
                            offsets[row[2] - 1] <= starts[gold] + r["answer_start"]
                            and starts[gold] + r["answer_start"] + len(r["text"])
                            <= offsets[row[2] - 1] + len(row[-1])
                            for _, row, _ in ranked[:limit]
                            for r in refs
                        )
                    )
            else:
                rows = books.candidates(db, "test", q)
                old = (*extract10.select(rows[0][-1], q), rows[0]) if rows else None
                new = book73.choose(q, rows, compact=mode == "compact")
            hits = []
            cited = []
            for name, answer in [("old", old), ("new", new)]:
                if not answer:
                    hits.append(False)
                    cited.append(False)
                    continue
                v, quote, row = answer
                chunk = row[-1]
                seq = row[2]
                start = offsets[seq - 1]
                checks[name + "_attempted"] += 1
                checks[name + "_verbatim"] += int(
                    v in quote and quote in chunks[seq - 1]
                )
                hits.append(any(train06.metrics(v, r["text"])[0] for r in refs))
                cited.append(
                    any(
                        start <= starts[gold] + r["answer_start"]
                        and starts[gold] + r["answer_start"] + len(r["text"])
                        <= start + len(chunk)
                        for r in refs
                    )
                )
            tally(scores, *hits)
            tally(sources, *cited)
            tally(joint, *(a and b for a, b in zip(hits, cited)))
    return dict(
        seed=seed,
        mode=mode,
        paragraphs=len(paras),
        chunks=len(chunks),
        answers=scores,
        reference_chunk=sources,
        joint=joint,
        checks=checks,
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:]), indent=2))
