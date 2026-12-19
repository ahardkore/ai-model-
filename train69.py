from collections import defaultdict
from pathlib import Path
import sys, json, hashlib
from fractions import Fraction
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import arithmetic09, word09, program10, rank69 as m, select65


def run(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "17f347dc51477c50d4efb83959dbb7c56297aba886e5544ee2aaed3024813465"
    ):
        raise ValueError("Expected GSM8K training split")
    groups = defaultdict(list)
    entries = defaultdict(list)
    for line in path.read_text().splitlines():
        row = json.loads(line)
        q = row["question"]
        parsed = word09.parse(q)
        if not parsed:
            continue
        fold = (
            int(hashlib.sha256(" ".join(q.lower().split()).encode()).hexdigest(), 16)
            % 5
        )
        groups[fold].append(
            (q, Fraction(row["answer"].split("####")[-1].strip().replace(",", "")))
        )
        code = arithmetic09.template(row, parsed)
        if code:
            entries[len(parsed[0])].append((fold, word09.embedding(parsed), code))
    X = []
    Y = []
    for fold, group in groups.items():
        bank = {}
        for n, items in entries.items():
            filtered = [(v, c) for f, v, c in items if f != fold]
            if filtered:
                matrix, codes = zip(*filtered)
                bank[n] = (np.rint(np.stack(matrix) * 127).astype("i1"), codes)
        for q, target in group:
            rows = program10.candidates(q, bank)
            hits = [r[0] == target for r in rows]
            if any(hits):
                X.append(m.features(q, rows))
                Y.extend(hits)
    x = np.concatenate(X)
    clf = HistGradientBoostingClassifier(
        max_iter=120,
        max_depth=6,
        max_leaf_nodes=24,
        min_samples_leaf=60,
        early_stopping=False,
        random_state=69,
    ).fit(x, Y)
    model = {"bias": clf._baseline_prediction.item()}
    for field in ("left", "right", "value", "feature_idx", "num_threshold"):
        a = np.zeros((120, 47), float if field in ("value", "num_threshold") else int)
        for i, (tree,) in enumerate(clf._predictors):
            nodes = tree.nodes
            a[i, : len(nodes)] = nodes[field]
            if field in ("left", "right"):
                a[i, : len(nodes)] = np.where(
                    nodes["is_leaf"], np.arange(len(nodes)), nodes[field]
                )
        model[
            {"feature_idx": "feature", "num_threshold": "threshold"}.get(field, field)
        ] = a
    np.testing.assert_allclose(
        select65.predict(x[:512], model), clf.decision_function(x[:512]), atol=1e-6
    )
    np.savez_compressed(m.MODEL, **model)
    return dict(groups=len(X), examples=len(Y), positive=sum(Y), features=x.shape[1])


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
