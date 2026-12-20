"""Fit joint correctness signal on the designated development folds only."""

import numpy as np
import json, sys
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import KFold


def fit(rows):
    x = []
    y = []
    for group in rows:
        for rank, (retrieval, conf, reader, em, f1, match) in enumerate(group):
            x.append([retrieval / 5, conf, reader / 10])
            y.append(int(em and match))
    model = LogisticRegression(C=1).fit(x, y)
    return dict(
        weights=(model.coef_[0] / [5, 1, 10]).tolist(), bias=float(model.intercept_[0])
    )


def score(model, row):
    return model["bias"] + sum(x * y for x, y in zip(model["weights"], row[:3]))


def train(path):
    rows = json.loads(path.read_text())
    assert len(rows) == 200
    result = []
    for train, test in KFold(5, shuffle=True, random_state=99).split(rows):
        model = fit([rows[i] for i in train])
        for i in test:
            winner = max(rows[i], key=lambda r: score(model, r))
            result.append([score(model, winner), winner[3], winner[5]])
    a = np.array(result)
    print("out-of-fold", a.sum(0), file=sys.stderr)
    for t in [1, 1.5, 2, 2.5]:
        b = a[a[:, 0] >= t]
        print(t, len(b), b.sum(0), file=sys.stderr)
    return fit(rows)


if __name__ == "__main__":
    print(json.dumps(train(Path(sys.argv[1])), indent=2))
