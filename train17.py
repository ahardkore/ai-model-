"""Rank gold paragraphs against hard negatives from other search results."""

import random, json, sys, hashlib
from pathlib import Path
from collections import Counter
import numpy as np, torch
import rank17, train06, extract10
from benchmark09 import tally


def run(path):
    torch.manual_seed(17)
    torch.set_num_threads(1)
    rng = random.Random(17)
    articles = json.loads(path.read_bytes())["data"]
    rng.shuffle(articles)

    def sample(group, n):
        pool = [
            (qa["question"], p["context"], qa["answers"])
            for a in group
            for p in a["paragraphs"]
            for qa in p["qas"]
            if qa["answers"]
        ]
        return rng.sample(pool, n)

    train = sample(articles[60:], 5000)
    valid = sample(articles[:60], 1000)
    X = []
    Y = []
    seen = set()
    for q, body, _ in train:
        seen.add(q)
        rows = rank17.search(q)
        texts = [r[3] for r in rows]
        if len(rows) == 12 and body in texts:
            X.append(rank17.features(q, rows))
            Y.append(texts.index(body))
    x = torch.tensor(np.stack(X))
    y = torch.tensor(Y)
    mu = x.mean((0, 1))
    std = x.std((0, 1)).clamp_min(0.03)
    x = (x - mu) / std
    model = torch.nn.Sequential(
        torch.nn.Linear(x.shape[-1], 24),
        torch.nn.ReLU(),
        torch.nn.Linear(24, 1, bias=False),
    )
    opt = torch.optim.AdamW(model.parameters(), lr=0.005)
    for epoch in range(12):
        for ids in torch.randperm(len(y)).split(64):
            loss = torch.nn.functional.cross_entropy(model(x[ids]).squeeze(-1), y[ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
    np.savez(
        rank17.MODEL,
        mu=mu.numpy(),
        std=std.numpy(),
        a=model[0].weight.detach().numpy().T,
        b=model[0].bias.detach().numpy(),
        c=model[2].weight.detach().numpy()[0],
    )
    rank17.weights.cache_clear()
    passages = Counter()
    answers = Counter()
    reachable = 0
    for q, body, refs in valid:
        if q in seen:
            continue
        rows = rank17.search(q)
        new = rank17.rerank(q, rows)
        reachable += any(r[3] == body for r in rows)

        def correct(results):
            if not results:
                return False
            value = extract10.select(results[0][3], q)[0]
            return any(train06.metrics(value, r["text"])[0] for r in refs)

        tally(
            passages, bool(rows and rows[0][3] == body), bool(new and new[0][3] == body)
        )
        tally(answers, correct(rows), correct(new))
    return dict(
        seed=17,
        train=len(y),
        reachable=reachable,
        passages=passages,
        answers=answers,
        sha256=hashlib.sha256(rank17.MODEL.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
