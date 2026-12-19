"""Learn associations from train-only retrieval contexts; no test passages or keys."""

from collections import Counter
import hashlib, json, re, sys
from pathlib import Path
import numpy as np
import choice08, choice09, choice10, train08, train09
from benchmark09 import tally


def build(root):
    from scipy.sparse import csr_matrix

    sentences = set()
    for source, item in train08.cases(root, "train"):
        if source != "CommonsenseQA":
            sentences.update(re.split(r"[.!?]\s+", item["para"].casefold()))
    docs = [choice10.terms(s) for s in sorted(sentences)]
    freq = Counter(w for d in docs for w in d)
    words = sorted(k for k, v in freq.items() if v >= 5)
    vocab = {w: i for i, w in enumerate(words)}
    offsets = [0]
    idx = []
    for d in docs:
        idx.extend(vocab[w] for w in d if w in vocab)
        offsets.append(len(idx))
    x = csr_matrix((np.ones(len(idx), "f"), idx, offsets), shape=(len(docs), len(words)))
    pairs = (x.T @ x).tocoo()
    keep = (pairs.row < pairs.col) & (pairs.data >= 2)
    keys = pairs.row[keep].astype("int64") * len(words) + pairs.col[keep]
    order = keys.argsort()
    np.savez_compressed(
        choice10.BANK,
        words=words,
        keys=keys[order].astype("u4"),
        counts=pairs.data[keep][order].astype("u2"),
        freq=np.array([freq[w] for w in words], dtype="f"),
    )
    return dict(sentences=len(docs), terms=len(words), pairs=len(keys))


def run(root):
    report = build(root)
    seen = set()
    pairs = set()
    rows = []
    for name, q, a, y in train08.examples(root, "train"):
        stem = tuple(choice08.tokens(q))
        seen.add(stem)
        key = (stem, tuple(sorted(a)))
        if key in pairs:
            continue
        pairs.add(key)
        rows.append((choice10.features(q, a), y))
    report["losses"] = train09.fit(rows, choice10.MODEL)
    for split in ("dev", "test"):
        scores = {}
        prior = seen.copy()
        for name, q, a, y in train08.examples(root, split):
            if split == "test" and name == "CommonsenseQA":
                continue
            key = tuple(choice08.tokens(q))
            if key in (seen if split == "test" else prior):
                continue
            seen.add(key)
            old = int(choice09.scores(choice09.features(q, a)).argmax())
            new = choice10.predict(q, a)
            tally(scores.setdefault(name, Counter()), old == y, new == y)
        report[split] = scores
    report["sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (choice10.MODEL, choice10.BANK, root / "qa2.zip")
    }
    return report


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
