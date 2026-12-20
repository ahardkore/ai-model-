from pathlib import Path
import sys, json
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import compare79, rank93, spans94 as m, train06, select65, mobile20


def run(path, db):
    _, cases = compare79.data(path)
    X = []
    Y = []
    net = mobile20.load()
    for q, opts, y, _ in cases[:1000]:
        original, hits, x = m.candidates(net, q, rank93.ranked(db, "test", q))
        if hits:
            X.append(x)
            Y.extend(train06.metrics(v, opts[y])[0] for v, _, _ in hits)
    x = np.concatenate(X)
    clf = HistGradientBoostingClassifier(
        max_iter=60,
        max_depth=6,
        max_leaf_nodes=24,
        min_samples_leaf=30,
        early_stopping=False,
        random_state=94,
    ).fit(x, Y)
    model = {"bias": clf._baseline_prediction.item()}
    for field in ("left", "right", "value", "feature_idx", "num_threshold"):
        a = np.zeros((60, 47), float if field in ("value", "num_threshold") else int)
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
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
