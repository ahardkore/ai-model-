import csv, sys, json, random
from pathlib import Path
from functools import lru_cache
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import tables99 as m, select65


@lru_cache(128)
def read(path):
    return m.parse(path.read_text().replace('\\"', '""'))


def cases(root, split):
    with (root / "data" / f"{split}.tsv").open() as stream:
        for r in csv.DictReader(stream, delimiter="\t"):
            yield root / r["context"], r["utterance"], set(
                map(m.norm, r["targetValue"].split("|"))
            )


def run(root):
    X = []
    Y = []
    rng = random.Random(99)
    for path, q, refs in cases(root, "training"):
        candidates, x = m.plans(read(path), q)
        hits = [set(map(m.norm, c.values)) == refs for c in candidates]
        if any(hits):
            indices = [i for i, h in enumerate(hits) if h]
            neg = [i for i, h in enumerate(hits) if not h]
            indices += rng.sample(neg, min(30, len(neg)))
            X.append(x[indices])
            Y.extend(hits[i] for i in indices)
    x = np.concatenate(X)
    clf = HistGradientBoostingClassifier(
        max_iter=100,
        max_depth=6,
        max_leaf_nodes=24,
        min_samples_leaf=30,
        early_stopping=False,
        random_state=99,
    ).fit(x, Y)
    model = {"bias": clf._baseline_prediction.item()}
    for field in ("left", "right", "value", "feature_idx", "num_threshold"):
        a = np.zeros((100, 47), float if field in ("value", "num_threshold") else int)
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
