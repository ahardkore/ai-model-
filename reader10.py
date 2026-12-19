"""Train on shuffled SQuAD training articles only. Validate on other training articles."""

from pathlib import Path
import random, sys, json, hashlib
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F
import extract09, extract10, train06


class Reader(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.start = nn.Linear(width, 48)
        self.blocks = nn.ModuleList(nn.Linear(144, 48) for _ in extract10.OFFSETS)
        self.out = nn.Linear(48, 2)

    def forward(self, x, valid):
        h = self.start(x).tanh()
        for d, layer in zip(extract10.OFFSETS, self.blocks):
            h = h * valid.unsqueeze(2)
            pad = F.pad(h, (0, 0, d, d))
            joined = torch.cat((pad[:, : -2 * d], h, pad[:, 2 * d :]), dim=2)
            h = h + layer(F.dropout(joined, 0.15, self.training)).tanh()
        return self.out(h).masked_fill(~valid.unsqueeze(2), -1e5)


def prepare(rows):
    data = []
    for _, _, body, q, refs in rows:
        spans, x = extract09.encode(body, q)
        start = refs[0]["answer_start"]
        end = start + len(refs[0]["text"])
        hits = [i for i, (a, b) in enumerate(spans) if a < end and b > start]
        if hits:
            data.append((x.astype("f2"), hits[0], hits[-1]))
    return sorted(data, key=lambda row: len(row[0]))


def epoch(net, rows, rng, opt=None):
    starts = list(range(0, len(rows), 32))
    net.train(opt is not None)
    if opt:
        rng.shuffle(starts)
    total = 0
    for i in starts:
        batch = rows[i : i + 32]
        length = len(batch[-1][0])
        x = np.zeros((len(batch), length, batch[0][0].shape[1]), "f")
        valid = np.zeros(x.shape[:2], bool)
        targets = []
        for j, (features, a, b) in enumerate(batch):
            x[j, : len(features)] = features
            valid[j, : len(features)] = True
            targets.append([a, b])
        with torch.set_grad_enabled(opt is not None):
            logits = net(torch.from_numpy(x), torch.from_numpy(valid))
            loss = F.cross_entropy(logits, torch.tensor(targets))
            if opt:
                opt.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(net.parameters(), 2.0)
                opt.step()
        total += float(loss.detach()) * len(batch)
    return total / len(rows)


def fit(path):
    torch.set_num_threads(2)
    torch.manual_seed(1010)
    rng = random.Random(1010)
    rows = list(train06.load(path))
    rng.shuffle(rows)
    holdout = {r[0] for r in rows[:15]}
    valid = prepare([r for r in rows if r[0] in holdout][:800])
    train = [r for r in rows if r[0] not in holdout][:36000]
    net = Reader(valid[0][0].shape[1])
    opt = torch.optim.AdamW(net.parameters(), lr=0.003)
    best = 1e6
    history = []
    for step in range(3):
        data = prepare(train[step * 12000 : (step + 1) * 12000])
        opt.param_groups[0]["lr"] = [0.003, 0.0015, 0.0007][step]
        for i in range(4):
            loss = epoch(net, data, rng, opt)
            val = epoch(net, valid, rng)
            history.append(dict(train=loss, validation=val))
            print(history[-1], flush=True)
            if val < best:
                best = val
                np.savez_compressed(
                    extract10.MODEL, **{k: v.detach().numpy() for k, v in net.state_dict().items()}
                )
        del data
    report = dict(
        training=len(train),
        validation=len(valid),
        history=history,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    Path("releases/v0.10/reader.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    fit(Path(sys.argv[1]))
