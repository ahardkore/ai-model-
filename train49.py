import json, random, hashlib
from collections import defaultdict, Counter
from benchmark09 import normalize
from choice09 import words, STOP
import relation49 as m, numpy as np


def fit(db):
    data = list(
        db.execute("select subject,value,v from facts where pack='nq' order by rowid")
    )
    random.Random(13).shuffle(data)
    index = defaultdict(list)
    terms = []
    labels = []
    for i, row in enumerate(data):
        t = set(words(row["subject"])) - STOP
        terms.append(t)
        labels.append(normalize(row["value"]))
        for w in sorted(t):
            index[w].append(i)
    X = []
    Y = []
    B = []
    for i in range(22000, 30000):
        q = data[i]["subject"]
        c = Counter()
        for w in sorted(terms[i]):
            if len(index[w]) < 3000:
                c.update(index[w])
        ids = [
            j
            for j in sorted(c, key=lambda j: -c[j] / len(terms[i] | terms[j]))[:45]
            if words(data[j]["subject"]) != words(q)
        ][:40]
        if len(ids) < 40 or not any(labels[i] == labels[j] for j in ids):
            continue
        rows = [data[j] for j in ids]
        X.append(m.features(q, rows))
        Y.append([labels[i] == labels[j] for j in ids])
        B.append(m.prior.signals(q, rows, [])[0])
    x = np.stack(X)
    y = np.array(Y, dtype="f")
    y /= y.sum(1, keepdims=True)
    base = np.stack(B)
    w = np.zeros(x.shape[-1], dtype="f")
    for step in range(150):
        z = base + x @ w
        z = np.exp(z - z.max(1, keepdims=True))
        z /= z.sum(1, keepdims=True)
        w -= 0.45 * (np.einsum("ij,ijk->k", z - y, x) / len(y) + 0.02 * w)
    np.savez(m.MODEL, w=w)
    return dict(
        groups=len(y),
        features=len(w),
        sha256=hashlib.sha256(m.MODEL.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    with m.prior.packs08.connect(m.prior.packs08.DEFAULT) as db:
        print(json.dumps(fit(db), indent=2))
