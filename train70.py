import csv, sys, numpy as np
from collections import Counter
from scipy.sparse import csr_matrix
import train67, school70 as m


def train(path, extra):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    with open(extra) as f:
        rows.extend(csv.DictReader(f))
    parsed = [m.math68.parse(train67.restore(row)) for row in rows]
    count = Counter(w for t, _ in parsed for w in set(t))
    vocab = {w for w, c in count.items() if c >= 24}
    sizes = np.array([len(n) for t, n in parsed])
    model = dict(vocab=sorted(vocab), sizes=sizes)
    kernel = 0
    all_bags = [m.bags(t, n, vocab) for t, n in parsed]
    for prefix, weight in m.WEIGHTS.items():
        bags = [entry[prefix] for entry in all_bags]
        width = 65536 if prefix == "a" else 16384
        df = np.zeros(width, dtype="f")
        for x in bags:
            df[list(x)] += 1
        idf = (1 + np.log((len(rows) + 1) / (df + 1))) ** 0.55
        idx = []
        values = []
        starts = []
        for x in bags:
            starts.append(len(idx))
            idx.extend(x)
            v = np.sqrt(list(x.values())) * idf[list(x)]
            values.extend(v / np.linalg.norm(v))
        a = csr_matrix((values, idx, starts + [len(idx)]), shape=(len(rows), width))
        kernel += weight * (a @ a.T).toarray()
        for key, value in dict(
            idx=np.array(idx, "i"), values=np.array(values, "f"), starts=starts, idf=idf
        ).items():
            model[prefix + key] = value
    kernel *= np.where(sizes[:, None] == sizes, 1, 0.32)
    codes, y = np.unique([r["Equation"] for r in rows], return_inverse=True)
    coeff = np.linalg.solve(
        kernel + kernel**2 + 0.13 * np.eye(len(rows)), np.eye(len(codes))[y]
    )
    np.savez_compressed(m.MODEL, **model, codes=codes, coeff=coeff.astype("f"))


if __name__ == "__main__":
    train(*sys.argv[1:])
