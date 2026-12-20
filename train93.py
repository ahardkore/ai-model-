from pathlib import Path
import json, sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import rank93 as m, compare79, select65, paragraph83, hybrid92


def run(path, db):
    _, cases = compare79.data(path)
    X = []
    Y = []
    for q, _, _, ref in cases[:2000]:
        if not ref:
            continue
        rows, x = m.features(
            q, paragraph83.candidates(db, "test", q), hybrid92.dense(db, "test", q)
        )
        hits = [r[-1] == ref for r in rows]
        if any(hits):
            X.append(x)
            Y.extend(hits)
    x = np.concatenate(X)
    clf = HistGradientBoostingClassifier(
        max_iter=120,
        max_depth=6,
        max_leaf_nodes=24,
        min_samples_leaf=60,
        early_stopping=False,
        random_state=93,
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
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
