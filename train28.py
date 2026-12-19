import json, random, torch, hashlib
import packs08, rank13, rank28, dense28, train13
from benchmark09 import normalize


def fit(db):
    torch.manual_seed(28)
    torch.set_num_threads(1)
    data = list(
        db.execute("select subject,value from facts where pack='nq' order by rowid")
    )
    random.Random(13).shuffle(data)
    if not dense28.dense(db, "test"):
        raise ValueError("Run dense28.py first")
    X = []
    Y = []
    for q, y in data[14000:22000]:
        key = packs08.norm(q)
        lex = [r for r in rank13.candidates(db, q, 42) if r["s"] != key][:40]
        semantic = [r for r in dense28.dense(db, q) if r["s"] != key]
        rows = dense28.fuse(lex, semantic)
        labels = [normalize(r["value"]) == normalize(y) for r in rows]
        if len(rows) == 40 and any(labels):
            X.append(rank28.features(q, rows, lex, semantic))
            Y.append(labels)
    groups = train13.fit_groups(X, Y, rank28.MODEL)
    return dict(
        groups=groups,
        sampled=8000,
        sha256=hashlib.sha256(rank28.MODEL.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    with packs08.connect(packs08.DEFAULT) as db:
        print(json.dumps(fit(db), indent=2))
