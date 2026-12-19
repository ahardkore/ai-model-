"""Five-fold cross-fitted program bank; test answers never enter model fitting."""

import json, sys, random, hashlib, math
from pathlib import Path
from collections import defaultdict
from fractions import Fraction
import numpy as np
import torch
from torch import nn
import word07, word09, program10, arithmetic09


def folds(path):
    groups = [[] for _ in range(6)]
    for row in map(json.loads, path.open()):
        q = row["question"]
        parsed = word09.parse(q)
        if not parsed:
            continue
        index = (
            int.from_bytes(
                hashlib.sha256(" ".join(q.lower().split()).encode()).digest()[:4], "little"
            )
            % 6
        )
        target = Fraction(row["answer"].split("#### ")[-1].strip().replace(",", ""))
        code = arithmetic09.template(row, parsed)
        entry = (len(parsed[0]), word09.embedding(parsed), code) if code else None
        groups[index].append((q, target, entry))
    for fold, items in enumerate(groups):
        rows = defaultdict(list)
        for i, other in enumerate(groups[:5]):
            if i == fold:
                continue
            for _, _, entry in other:
                if entry:
                    n, v, code = entry
                    rows[n].append((v, code))
        bank = {
            n: (np.rint(np.stack([r[0] for r in data]) * 127).astype("i1"), [r[1] for r in data])
            for n, data in rows.items()
        }
        for q, target, _ in items:
            choices = program10.candidates(q, bank)
            hits = [val == target for val, code, features in choices]
            if any(hits):
                yield fold, np.asarray([r[2] for r in choices], dtype="f"), np.array(hits)


def train(path):
    torch.manual_seed(101)
    torch.set_num_threads(1)
    rng = random.Random(101)
    rows = list(folds(path))
    split = sum(fold != 5 for fold, x, y in rows)
    values = np.concatenate([x for _, x, _ in rows[:split]])
    mean = values.mean(0)
    std = values.std(0).clip(0.05)
    width = len(mean)
    size = max(len(x) for _, x, _ in rows)
    X = torch.zeros(len(rows), size, width)
    valid = torch.zeros(len(rows), size, dtype=torch.bool)
    target = valid.clone()
    for i, (_, x, y) in enumerate(rows):
        X[i, : len(y)] = torch.from_numpy(((x - mean) / std).clip(-5, 5))
        valid[i, : len(y)] = True
        target[i, : len(y)] = torch.from_numpy(y)
    net = nn.Sequential(
        nn.Linear(width, 96), nn.ReLU(), nn.Linear(96, 48), nn.ReLU(), nn.Linear(48, 1)
    )
    opt = torch.optim.AdamW(net.parameters(), lr=0.002)
    best = -1
    history = []
    indices = list(range(split))
    for epoch in range(28):
        net.train()
        rng.shuffle(indices)
        for start in range(0, split, 48):
            ids = indices[start : start + 48]
            logits = net(X[ids]).squeeze(-1).masked_fill(~valid[ids], -1e6)
            loss = (
                logits.logsumexp(1) - logits.masked_fill(~target[ids], -1e6).logsumexp(1)
            ).mean()
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 2)
            opt.step()
        with torch.no_grad():
            pred = net(X[split:]).squeeze(-1).masked_fill(~valid[split:], -1e6).argmax(1)
            correct = int(target[split:].gather(1, pred[:, None]).sum())
            history.append(correct)
            if correct > best:
                best = correct
                np.savez_compressed(
                    program10.MODEL,
                    mean=mean,
                    std=std,
                    **{k: v.numpy() for k, v in net.state_dict().items()}
                )
    return dict(
        train_reachable=split, validation_reachable=len(rows) - split, validation_correct=history
    )


def evaluate(path):
    score = {}
    for i, (q, y) in enumerate(word07.records(path)):
        row = score.setdefault(
            "first1000" if i < 1000 else "remaining",
            dict(total=0, old=0, new=0, old_attempts=0, attempts=0, fixed=0, regressed=0),
        )
        a = word09.predict(q)
        b = program10.predict(q)
        old = bool(a and a[0] == y)
        new = bool(b and b[0] == y)
        row["old_attempts"] += int(bool(a))
        row["total"] += 1
        row["old"] += int(old)
        row["new"] += int(new)
        row["attempts"] += int(bool(b))
        row["fixed"] += int(new and not old)
        row["regressed"] += int(old and not new)
    return score


if __name__ == "__main__":
    source, test = map(Path, sys.argv[1:])
    report = train(source)
    report["results"] = evaluate(test)
    report["sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, test, program10.MODEL)
    }
    print(json.dumps(report, indent=2))
