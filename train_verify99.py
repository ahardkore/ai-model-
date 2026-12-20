"""Same-passage contrastive supervision from SQuAD 1.1; no text stored in weights."""

from pathlib import Path
import sys, json, random, hashlib
from collections import Counter
import numpy as np
import verify99 as m, select65

TRAIN = "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955"
DEV = "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9"


def read(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Unexpected SQuAD snapshot")
    return json.loads(raw)["data"]


def pairs(data, exclude):
    rng = random.Random(199)
    for article in data:
        for p in article["paragraphs"]:
            body = p["context"]
            items = list(p["qas"])
            rng.shuffle(items)
            if body in exclude:
                continue
            for left, right in zip(items[::2], items[1::2]):
                a, b = [record["answers"][0]["text"] for record in (left, right)]

                def overlap(a, other):
                    aa = " " + " ".join(m.words(a)) + " "
                    return any(
                        aa in " " + " ".join(m.words(r["text"])) + " "
                        or " " + " ".join(m.words(r["text"])) + " " in aa
                        for r in other["answers"]
                    )

                if overlap(a, right) or overlap(b, left):
                    continue
                for record, correct, wrong in [(left, a, b), (right, b, a)]:
                    q = record["question"]
                    x = m.features(q, correct, body)
                    z = m.features(q, wrong, body)
                    if x is not None and z is not None:
                        yield x, z


def matrix(data, exclude):
    x = np.array(list(pairs(data, exclude)))
    return x.reshape(-1, x.shape[-1]), np.tile([1, 0], len(x))


def train(path):
    from sklearn.ensemble import HistGradientBoostingClassifier

    x, Y = matrix(read(path, TRAIN), set())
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
    return dict(examples=len(Y), positive=int(Y.sum()), features=x.shape[1])


def evaluate(train_path, dev_path):
    from sklearn.metrics import roc_auc_score

    exclude = {p["context"] for a in read(train_path, TRAIN) for p in a["paragraphs"]}
    x, y = matrix(read(dev_path, DEV), exclude)
    scores = select65.predict(x, m.model())
    yes = scores >= 0
    return dict(
        total=len(y),
        baseline_literal_match=int(y.sum()),
        correct=int((yes == y).sum()),
        true_positive=int(yes[::2].sum()),
        false_positive=int(yes[1::2].sum()),
        ranked_correct=int((scores[::2] > scores[1::2]).sum()),
        pairs=len(y) // 2,
        auc=round(float(roc_auc_score(y, scores)), 5),
    )


if __name__ == "__main__":
    args = list(map(Path, sys.argv[1:]))
    print(json.dumps(train(*args) if len(args) == 1 else evaluate(*args), indent=2))
