"""Train on original train splits; select by train-only validation loss."""

import hashlib, json, sys, tarfile
from pathlib import Path
from collections import Counter
import numpy as np
import choice08, choice09 as model
from train08 import examples


def convert(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "bc613419765661159d9c30d4a611753288c6b96db984a70fb41c64a961c7e647"
    ):
        raise ValueError("Potion digest")
    with tarfile.open(path) as archive:
        vocab = json.load(archive.extractfile("package/models/tokenizer.json"))["model"]["vocab"]
        data = archive.extractfile("package/models/model.safetensors").read()
    matrix = np.frombuffer(
        data, dtype="<f4", offset=8 + int.from_bytes(data[:8], "little")
    ).reshape(len(vocab), 256)
    scale = np.maximum(abs(matrix).max(1), 1e-12) / 127
    quant = np.rint(matrix / scale[:, None]).astype("i1")
    np.savez_compressed(
        model.VECTORS, words=sorted(vocab, key=vocab.get), matrix=quant, scale=scale
    )
    return float(np.mean((quant * scale[:, None] - matrix) ** 2))


def fit(rows, output=model.MODEL):
    rng = np.random.default_rng(909)
    rng.shuffle(rows)
    values = np.concatenate([x for x, y in rows[1000:]])
    mean = values.mean(0)
    std = np.maximum(values.std(0), 0.01)
    n = len(rows)
    k = max(len(x) for x, y in rows)
    X = np.zeros((n, k, len(mean)), "f")
    mask = np.full((n, k), -1e5, "f")
    labels = []
    for i, (x, y) in enumerate(rows):
        X[i, : len(x)] = np.clip((x - mean) / std, -6, 6)
        mask[i, : len(x)] = 0
        labels.append(y)
    Y = np.eye(k, dtype="f")[labels]
    params = [
        rng.normal(0, 0.08, size=(len(mean), 32)).astype("f"),
        np.zeros(32, "f"),
        rng.normal(0, 0.1, size=32).astype("f"),
    ]
    m, v = [[np.zeros_like(w) for w in params] for _ in range(2)]
    best = 1e9
    losses = []
    step = 0
    for epoch in range(18):
        order = rng.permutation(np.arange(1000, n))
        for start in range(0, len(order), 128):
            idx = order[start : start + 128]
            x = X[idx]
            step += 1
            h = np.tanh(x @ params[0] + params[1])
            s = h @ params[2] + mask[idx]
            p = np.exp(s - s.max(1, keepdims=True))
            g = (p / p.sum(1, keepdims=True) - Y[idx]) / len(idx)
            dh = (g[..., None] * params[2] * (1 - h * h)).reshape(-1, 32)
            grads = [x.reshape(-1, len(mean)).T @ dh, dh.sum(0), h.reshape(-1, 32).T @ g.ravel()]
            for i, grad in enumerate(grads):
                m[i] = 0.9 * m[i] + 0.1 * grad
                v[i] = 0.999 * v[i] + 0.001 * grad * grad
                params[i] -= (
                    0.003 * (m[i] / (1 - 0.9**step)) / (np.sqrt(v[i] / (1 - 0.999**step)) + 1e-8)
                )
        logits = np.tanh(X[:1000] @ params[0] + params[1]) @ params[2] + mask[:1000]
        loss = float(np.mean(np.logaddexp.reduce(logits, 1) - (logits * Y[:1000]).sum(1)))
        losses.append(loss)
        if loss < best:
            best = loss
            np.savez(
                output, mean=mean, std=std, hidden=params[0], bias=params[1], out=params[2]
            )
    return losses


def run(root, archive):
    report = {"embedding_mse": convert(archive)}
    seen = set()
    rows = []
    duplicates = 0
    conflicts = 0
    keys = {}
    for name, q, a, y in examples(root, "train"):
        stem = tuple(choice08.tokens(q))
        seen.add(stem)
        key = (stem, tuple(sorted(a)))
        if key in keys:
            duplicates += 1
            conflicts += int(keys[key] != a[y])
            continue
        keys[key] = a[y]
        rows.append((model.features(q, a), y))
    report.update(
        unique_stems=len(seen),
        duplicates=duplicates,
        conflicts=conflicts,
        training=len(rows) - 1000,
        validation=1000,
        losses=fit(rows),
    )
    result = {}
    excluded = 0
    for name, q, a, y in examples(root, "dev"):
        if tuple(choice08.tokens(q)) in seen:
            excluded += 1
            continue
        r = result.setdefault(name, Counter())
        r["total"] += 1
        x = model.features(q, a)
        old = choice08.predict(q, a) == y
        new = int(model.scores(x).argmax()) == y
        r["old"] += int(old)
        r["new"] += int(new)
        r["cosine"] += int(x[:, 0].argmax() == y)
        r["fixed"] += int(new and not old)
        r["regressed"] += int(old and not new)
    report.update(dev=result, excluded=excluded)
    return report


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
