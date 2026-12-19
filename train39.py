import gzip, json, sys, hashlib
from collections import Counter
import numpy as np
from scipy.sparse import csr_matrix
import arithmetic39 as m


def fit():
    bank = json.loads(gzip.decompress(m.base.BANK.read_bytes()))
    labels = sorted(
        k for k, n in Counter(m.pattern(c) for _, c in bank).items() if n >= 8
    )
    rows = [
        (m.features(q), labels.index(m.pattern(c)))
        for q, c in bank
        if m.pattern(c) in labels
    ]
    keys = sorted(
        k for k, n in Counter(k for x, _ in rows for k in x).items() if n >= 5
    )
    v = {k: i for i, k in enumerate(keys)}
    idx = []
    ptr = [0]
    for x, _ in rows:
        idx.extend(v[k] for k in x if k in v)
        ptr.append(len(idx))
    x = csr_matrix(
        (
            np.repeat(np.maximum(1, np.diff(ptr)) ** -0.5, np.diff(ptr)).astype("f"),
            idx,
            ptr,
        ),
        shape=(len(rows), len(keys)),
    )
    y = np.array([i for _, i in rows])
    w = np.zeros((len(keys), len(labels)), "f")
    b = np.zeros(len(labels), "f")
    rng = np.random.default_rng(39)
    acc = np.zeros_like(w)
    for epoch in range(12):
        for batch in np.array_split(rng.permutation(len(rows)), 20):
            a = x[batch]
            z = a @ w + b
            z = np.exp(z - z.max(1, keepdims=True))
            z /= z.sum(1, keepdims=True)
            z[np.arange(len(batch)), y[batch]] -= 1
            g = a.T @ z
            acc += g * g
            w -= 0.24 * g / np.sqrt(acc + 0.03)
            b -= 0.003 * z.sum(0)
    np.savez_compressed(m.MODEL, labels=labels, keys=keys, weights=w, bias=b)
    print(
        json.dumps(
            dict(
                rows=len(rows),
                keys=len(keys),
                labels=len(labels),
                sha256=hashlib.sha256(m.MODEL.read_bytes()).hexdigest(),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    fit()
