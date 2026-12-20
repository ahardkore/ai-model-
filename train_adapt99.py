from pathlib import Path
import sqlite3, sys, json, random
from contextlib import closing
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
import train_verify99, train06, evidence16, select65, adapt99 as m


def dataset(file, training):
    data = train_verify99.read(
        file, train_verify99.TRAIN if training else train_verify99.DEV
    )
    rows = []
    cases = []
    for article in data:
        title = article["title"].replace("_", " ")
        for p in article["paragraphs"]:
            body = p["context"]
            rows.append((title, body))
            for item in p["qas"]:
                cases.append(
                    (item["question"], [a["text"] for a in item["answers"]], body)
                )
    random.Random(1999).shuffle(cases)
    return rows, cases


def index(rows):
    db = sqlite3.connect(":memory:")
    db.execute(
        "create virtual table passages using fts5(title,body,tokenize='porter unicode61')"
    )
    db.executemany("insert into passages values (?,?)", rows)
    return db


def lookup(db, q):
    terms = evidence16.terms(q)
    if not terms:
        return []
    return db.execute(
        "select title,body from passages where passages match ? order by bm25(passages,0.5,1) limit 6",
        (" OR ".join('"' + t + '"' for t in terms),),
    ).fetchall()


def run(path, count):
    rows, cases = dataset(path, True)
    X = []
    Y = []
    with closing(index(rows)) as db:
        for q, refs, body in cases[:count]:
            pool = lookup(db, q)
            if not pool:
                continue
            original, hits, x = m.candidates(q, pool)
            if hits:
                X.append(x)
                Y.extend(
                    int(any(train06.metrics(v, r)[0] for r in refs)) for v, _, _ in hits
                )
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
    print(json.dumps(run(Path(sys.argv[1]), int(sys.argv[2])), indent=2))
