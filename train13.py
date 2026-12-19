import json, sys, random
from pathlib import Path
from collections import Counter
import numpy as np
import rank13, packs08, retrieval09
from benchmark09 import normalize, tally


def train(db):
    import torch

    torch.manual_seed(13)
    torch.set_num_threads(1)
    data = list(
        db.execute("select subject,value from facts where pack='nq' order by rowid")
    )
    random.Random(13).shuffle(data)
    X = []
    Y = []
    for q, y in data[:14000]:
        rows = [r for r in rank13.candidates(db, q, 42) if packs08.norm(q) != r["s"]][
            :40
        ]
        labels = [normalize(r["value"]) == normalize(y) for r in rows]
        if len(rows) == 40 and any(labels):
            X.append(rank13.features(q, rows))
            Y.append(labels)
    return fit_groups(X, Y, rank13.MODEL)


def fit_groups(X, Y, output):
    import torch

    x = torch.tensor(np.stack(X))
    y = torch.tensor(Y, dtype=torch.float32)
    y /= y.sum(1, keepdim=True)
    mu = x.mean((0, 1))
    std = x.std((0, 1)).clamp_min(0.05)
    x = (x - mu) / std
    net = torch.nn.Sequential(
        torch.nn.Linear(x.shape[-1], 32),
        torch.nn.ReLU(),
        torch.nn.Linear(32, 1, bias=False),
    )
    opt = torch.optim.AdamW(net.parameters(), lr=0.006)
    for epoch in range(12):
        for i in torch.randperm(len(y)).split(64):
            loss = torch.nn.functional.cross_entropy(net(x[i]).squeeze(-1), y[i])
            opt.zero_grad()
            loss.backward()
            opt.step()
    np.savez(
        output,
        mu=mu.numpy(),
        std=std.numpy(),
        a=net[0].weight.detach().numpy().T,
        b=net[0].bias.detach().numpy(),
        c=net[2].weight.detach().numpy()[0],
    )
    return len(y)


def evaluate(db, path):
    scores = Counter()
    seen = set()
    for line in path.read_text().splitlines()[1000:]:
        row = json.loads(line)
        q = row["question"]
        key = packs08.norm(q)
        if key in seen or packs08.exact(db, q, pack="nq"):
            continue
        seen.add(key)
        gold = set(map(normalize, row["answer"]))
        old = retrieval09.related(db, q)
        new = rank13.related(db, q)

        def hit(rows):
            return any(normalize(r["value"]) in gold for r in rows)

        tally(scores, hit(old[:1]), hit(new[:1]))
        scores["old3"] += hit(old)
        scores["new3"] += hit(new)
        scores["pool40"] += hit(rank13.candidates(db, q))
    return scores


if __name__ == "__main__":
    with packs08.connect(packs08.DEFAULT) as db:
        print(
            json.dumps(
                dict(train_groups=train(db), scores=evaluate(db, Path(sys.argv[1]))),
                indent=2,
            )
        )
