import json, numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import dense64, dense28, packs08, select65 as m


def run(db, sample_size=16000, seed=65):
    path = dense64.INDEX
    digest, keys, v = dense28.load(path, path.stat().st_mtime_ns)
    assert digest == dense28.version(db)
    data = {
        r["s"]: r
        for r in db.execute("select s,subject,value from facts where pack='nq'")
    }
    rows = [data[k.decode()] for k in keys]
    ids = np.random.default_rng(seed).permutation(len(rows))[:sample_size]
    ids = ids[: len(ids) // 64 * 64]
    X = []
    Y = []
    for batch in ids.reshape(-1, 64):
        scores = v[batch] @ v.T
        scores[np.arange(len(batch)), batch] = -np.inf
        for i, s in zip(batch, scores):
            j = np.argpartition(-s, 15)[:16]
            j = j[np.argsort(-s[j])]
            hits = [rows[k] for k in j]
            X.append(m.features(rows[i]["subject"], hits, s[j]))
            Y.extend(
                m.normalize(r["value"]) == m.normalize(rows[i]["value"]) for r in hits
            )
    x = np.concatenate(X)
    clf = HistGradientBoostingClassifier(
        max_iter=120,
        max_depth=6,
        max_leaf_nodes=24,
        min_samples_leaf=60,
        early_stopping=False,
        random_state=65,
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
        m.predict(x[:512], model), clf.decision_function(x[:512]), atol=1e-6
    )
    np.savez_compressed(m.MODEL, **model)
    return dict(groups=len(ids), examples=len(Y), positive=sum(Y), features=x.shape[1])


if __name__ == "__main__":
    with packs08.connect(packs08.DEFAULT) as db:
        print(json.dumps(run(db), indent=2))
