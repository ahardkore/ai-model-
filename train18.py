import json, sys, random, hashlib
from pathlib import Path
from collections import Counter
import numpy as np, torch
import train06, extract18 as reader
from benchmark09 import tally


def fit(path):
    rows = list(train06.load(path))
    random.Random(1010).shuffle(rows)
    exclude = {r[0] for r in rows[:15]}
    train = [r for r in rows if r[0] not in exclude][36000:60000]
    X = []
    Y = []
    for _, _, body, q, refs in train:
        pairs, x = reader.candidates(body, q)
        start = refs[0]["answer_start"]
        target = (start, start + len(refs[0]["text"]))
        if len(x) == reader.K and target in pairs:
            X.append(x)
            Y.append(pairs.index(target))
    torch.manual_seed(18)
    torch.set_num_threads(1)
    x = torch.tensor(np.stack(X))
    y = torch.tensor(Y)
    mu = x.mean((0, 1))
    std = x.std((0, 1)).clamp_min(0.05)
    x = ((x - mu) / std).clamp(-5, 5)
    model = torch.nn.Sequential(
        torch.nn.Linear(x.shape[-1], 64),
        torch.nn.ReLU(),
        torch.nn.Linear(64, 1, bias=False),
    )
    opt = torch.optim.AdamW(model.parameters(), lr=0.003)
    for epoch in range(10):
        for ids in torch.randperm(len(y)).split(128):
            loss = torch.nn.functional.cross_entropy(model(x[ids]).squeeze(-1), y[ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
    np.savez(
        reader.MODEL,
        mu=mu.numpy(),
        std=std.numpy(),
        a=model[0].weight.detach().numpy().T,
        b=model[0].bias.detach().numpy(),
        c=model[2].weight.detach().numpy()[0],
    )
    reader.weights.cache_clear()
    return dict(
        sample=len(train),
        eligible=len(Y),
        corrections=sum(i != 0 for i in Y),
        replay=Y.count(0),
        sha256=hashlib.sha256(reader.MODEL.read_bytes()).hexdigest(),
    )


def evaluate(path):
    report = Counter()
    for _, _, body, q, refs in train06.load(path):
        pairs, x = reader.candidates(body, q)
        hits = []
        for name, k in [("old", 0), ("new", reader.pick(x))]:
            i, j = pairs[k]
            em, f1 = map(
                max, zip(*(train06.metrics(body[i:j], r["text"]) for r in refs))
            )
            hits.append(em)
            report[name + "_f1"] += f1
        tally(report, *hits)
    for name in ("old_f1", "new_f1"):
        report[name] /= report["total"]
    return report


if __name__ == "__main__":
    print(
        json.dumps(
            dict(training=fit(Path(sys.argv[1])), dev=evaluate(Path(sys.argv[2]))),
            indent=2,
        )
    )
