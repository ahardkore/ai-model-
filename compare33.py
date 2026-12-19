"""Closed-corpus QA. Index only contexts; never use question labels for retrieval."""

from pathlib import Path
import sqlite3, tempfile, shutil, json, random, sys, re
from contextlib import closing
from collections import Counter
from benchmark09 import tally
from accuracy22 import ROOT, norm
import evidence33 as reader, train06, manuals21, mobile20, evidence16, extract10


def run(path=None):
    net = mobile20.load()
    scores = Counter()
    one = Counter()
    source = Counter()
    with tempfile.TemporaryDirectory() as folder:
        if path:
            index = Path(folder) / "test.db"
            shutil.copyfile(evidence16.INDEX, index)
            cases = list(train06.load(path))
            contexts = list(
                dict.fromkeys(
                    (title.replace("_", " "), body) for title, _, body, _, _ in cases
                )
            )
            with closing(sqlite3.connect(index)) as db:
                db.executemany("insert into passages values(?,?,'SQuAD dev')", contexts)
                db.commit()
                size = db.execute("select count(*) from passages").fetchone()[0]
            cases = random.Random(33).sample(cases, 300)
        else:
            cases = json.loads((ROOT / "v0.22/exam.json").read_text())
            size = (
                manuals21.index().execute("select count(*) from passages").fetchone()[0]
            )
        for case in cases:
            if path:
                _, _, gold, q, refs = case
                rows = reader.wiki(q, index)

                def hit(s):
                    return any(train06.metrics(s, r["text"])[0] for r in refs)

                old = extract10.select(rows[0][1], q)[0] if rows else ""
                old_source = bool(rows and rows[0][1] == gold)
            else:
                ref, q, *refs = case
                gold = (
                    manuals21.index()
                    .execute("select body from passages where rowid=?", (ref,))
                    .fetchone()[0]
                )
                rows = reader.manual(q)

                def hit(s):
                    return norm(s) in set(map(norm, refs))

                ids = re.findall(r"· excerpt (\d+)", manuals21.respond(q))
                old_source = bool(ids and int(ids[0]) == ref)
                old = (
                    net.select(
                        manuals21.index()
                        .execute("select body from passages where rowid=?", (ids[0],))
                        .fetchone()[0],
                        q,
                    )[0]
                    if ids
                    else ""
                )
            candidates = reader.evaluate(net, q, rows)
            chosen = reader.best(candidates)
            answer = chosen[1] if chosen else ""
            tally(scores, hit(old), hit(answer))
            tally(one, hit(candidates[0][1] if candidates else ""), hit(answer))
            tally(source, old_source, bool(chosen and rows[chosen[-1]][1] == gold))
            scores["attempts"] += int(bool(answer))
            source["available"] += int(any(body == gold for _, body in rows))
    return dict(
        passages=size, scores=scores, single_mobile_vs_four=one, reference_source=source
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]) if len(sys.argv) > 1 else None), indent=2))
