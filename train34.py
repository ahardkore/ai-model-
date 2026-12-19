from collections import Counter
import json, sys, hashlib
from pathlib import Path
from scipy.sparse import csr_matrix
from benchmark09 import tally
from train27 import SHA
import intent34 as m, numpy as np


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Dataset mismatch")
    d = json.loads(path.read_bytes())
    labels = m.base.load()["labels"].tolist()
    rows = d["train"]
    valid = d["val"]
    counts = Counter(k for q, _ in rows for k in m.grams(q))
    keys = sorted(k for k, v in counts.items() if v >= 4)
    vocab = {k: i for i, k in enumerate(keys)}
    indices = []
    ptr = [0]
    for q, _ in rows:
        indices.extend(vocab[k] for k in m.grams(q) if k in vocab)
        ptr.append(len(indices))
    x = csr_matrix((np.ones(len(indices)), indices, ptr), shape=(len(rows), len(keys)))
    y = np.eye(len(labels))[[labels.index(t) for _, t in rows]]
    from scipy.sparse.linalg import cg, LinearOperator

    op = LinearOperator((len(rows),) * 2, matvec=lambda v: x @ (x.T @ v) + 12 * v)
    w = np.stack([x.T @ cg(op, t, rtol=0.001)[0] for t in y.T], axis=1).astype("f")
    a = np.stack([m.base.logits(q) for q, _ in valid])
    b = np.stack([m.extra(q, vocab, w) for q, _ in valid])
    gold = np.array([labels.index(t) for _, t in valid])
    scores = {
        s: int(((a + s * b).argmax(1) == gold).sum())
        for s in (0, 10, 20, 40, 80, 160, 320)
    }
    scale = max(scores, key=scores.get)
    np.savez_compressed(m.MODEL, keys=keys, weights=w, scale=scale)
    m.load.cache_clear()
    seen = {tuple(m.base.words(q)) for q, _ in rows + valid}
    report = Counter()
    for q, t in d["test"]:
        key = tuple(m.base.words(q))
        if key in seen:
            continue
        seen.add(key)
        tally(report, m.base.predict(q) == t, m.predict(q) == t)
    return dict(
        validation=scores,
        scale=scale,
        scores=report,
        sha256=hashlib.sha256(m.MODEL.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
