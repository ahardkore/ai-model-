import json, sys, random, hashlib
from pathlib import Path
from collections import Counter
import numpy as np, torch
import train06, extract18 as reader, extract19 as context
from benchmark09 import tally


def fit(path):
    rows = list(train06.load(path))
    random.Random(1010).shuffle(rows)
    exclude = {r[0] for r in rows[:15]}
    train = [r for r in rows if r[0] not in exclude][60000:]
    P = []
    X = []
    Y = []
    for _, _, body, q, refs in train:
        pairs, x = reader.candidates(body, q)
        start = refs[0]["answer_start"]
        target = (start, start + len(refs[0]["text"]))
        if len(x) == reader.K and target in pairs:
            p, f = context.features(body, q, pairs, x)
            P.append(p)
            X.append(f)
            Y.append(pairs.index(target))
    torch.manual_seed(19)
    torch.set_num_threads(1)
    x = torch.tensor(np.stack(X))
    y = torch.tensor(Y)
    p = torch.tensor(np.stack(P))
    mu = x[2000:].mean((0, 1))
    std = x[2000:].std((0, 1)).clamp_min(0.05)
    x = ((x - mu) / std).clamp(-5, 5)
    model = torch.nn.Sequential(
        torch.nn.Linear(x.shape[-1], 64),
        torch.nn.ReLU(),
        torch.nn.Linear(64, 1, bias=False),
    )
    opt = torch.optim.AdamW(model.parameters(), lr=0.003)
    best = -1e9
    for epoch in range(8):
        for ids in (torch.randperm(len(y) - 2000) + 2000).split(128):
            loss = torch.nn.functional.cross_entropy(
                p[ids] + model(x[ids]).squeeze(-1), y[ids]
            )
            opt.zero_grad()
            loss.backward()
            opt.step()
        with torch.no_grad():
            scores = p[:2000] + model(x[:2000]).squeeze(-1)
            old = p[:2000].argmax(1)
            new = scores.argmax(1)
            gold = y[:2000]
            gap = scores.max(1).values - scores[torch.arange(2000), old]
            for threshold in (0, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2):
                pred = torch.where(gap > threshold, new, old)
                fixed = int(((pred == gold) & (old != gold)).sum())
                lost = int(((pred != gold) & (old == gold)).sum())
                utility = fixed - 1.35 * lost
                if utility > best:
                    best = utility
                    chosen = dict(
                        epoch=epoch + 1, threshold=threshold, fixed=fixed, lost=lost
                    )
                    np.savez(
                        context.MODEL,
                        threshold=threshold,
                        mu=mu.numpy(),
                        std=std.numpy(),
                        a=model[0].weight.detach().numpy().T,
                        b=model[0].bias.detach().numpy(),
                        c=model[2].weight.detach().numpy()[0],
                    )
    context.weights.cache_clear()
    return dict(
        sample=len(train),
        eligible=len(Y),
        validation=2000,
        chosen=chosen,
        fit=len(Y) - 2000,
        sha256=hashlib.sha256(context.MODEL.read_bytes()).hexdigest(),
    )


def evaluate(path):
    report = Counter()
    for _, _, body, q, refs in train06.load(path):
        pairs, x = reader.candidates(body, q)
        hits = []
        for name, k in [
            ("old", reader.pick(x)),
            ("new", context.pick(*context.features(body, q, pairs, x))),
        ]:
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
