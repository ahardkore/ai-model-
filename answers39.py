"""Paired end-to-end comparison; resumable and separate from v0.35."""

import json, random, sys, hashlib
from pathlib import Path
from collections import Counter
from benchmark09 import tally
import arithmetic39 as model, word07, teacher11


def run(path, folder):
    data = list(word07.records(path))
    folder.mkdir(exist_ok=True, parents=True)
    files = [
        path,
        model.MODEL,
        model.base.BANK,
        *[
            Path(m.__file__)
            for m in (model, model.base, model.base.arithmetic37, teacher11)
        ],
    ]
    key = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()
    log = folder / (key + ".json")
    saved = json.loads(log.read_bytes()) if log.exists() else {}
    net = teacher11.load()
    scores = Counter()
    for i in random.Random(1212).sample(range(len(data)), 64):
        q, y = data[i]
        row = saved.setdefault(str(i), {})
        for name, fn in [("old", model.base.select), ("new", model.select)]:
            if name not in row:
                r = model.base.predict(net, q, fn)
                row[name] = None if r is None else bool(r[0] == y)
                tmp = log.with_suffix(".tmp")
                tmp.write_text(json.dumps(saved))
                tmp.replace(log)
        tally(scores, bool(row["old"]), bool(row["new"]))
        scores["attempts"] += int(row["new"] is not None)
        scores["old_attempts"] += int(row["old"] is not None)
        print(dict(scores), flush=True)
    (folder / "results.json").write_text(
        json.dumps(dict(digest=key, scores=scores), indent=2) + "\n"
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
