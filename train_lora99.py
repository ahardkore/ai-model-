"""Supervised next-token adaptation with exact vocabulary loss on cached activations."""

import sys, json
from pathlib import Path
import numpy as np
import lora99, qwen09


def loss(h, x, y, A, B, norm, head):
    z = h @ A.T
    r = x + z @ B.T
    inv = 1 / np.sqrt((r * r).mean(1, keepdims=True) + 1e-6)
    u = r * inv
    logits = (u * norm) @ head.T
    logits -= logits.max(1, keepdims=True)
    idx = np.arange(len(y)), y
    correct = logits.argmax(1) == y
    target = logits[idx].copy()
    np.exp(logits, out=logits)
    s = logits.sum(1, keepdims=True)
    nll = np.log(s[:, 0]) - target
    logits /= s
    logits[idx] -= 1
    grad = (logits @ head) * (norm / len(y))
    dr = (grad - u * (grad * u).mean(1, keepdims=True)) * inv
    return nll, correct, (dr @ B).T @ h, dr.T @ z


def weights():
    import gguf

    reader = gguf.GGUFReader(str(qwen09.QWEN))
    tensors = {t.name: t for t in reader.tensors}
    emb = tensors["token_embd.weight"]
    head = np.empty((len(emb.data), 1024), dtype="f")
    for offset in range(0, len(head), 2048):
        head[offset : offset + 2048] = gguf.dequantize(
            emb.data[offset : offset + 2048], emb.tensor_type
        )
    return tensors["output_norm.weight"].data.copy(), head


def run(cache, dest):
    with np.load(cache) as z:
        h, x, y, lengths = [z[k] for k in ("h", "x", "y", "lengths")]
    split = sum(lengths[:-64])
    assert split > 0
    scale = np.maximum(1, np.sqrt((h[:split] ** 2).mean(0)))
    h = h / scale
    rng = np.random.default_rng(1999)
    rank = 8
    A = rng.normal(0, 0.02, (rank, h.shape[1])).astype("f")
    B = np.zeros((x.shape[1], rank), "f")
    mom = [np.zeros_like(v) for v in (A, B)]
    var = [v.copy() for v in mom]
    norm, head = weights()
    step = 0
    report = []
    best = float("inf")
    selected = 0
    for epoch in range(7):
        if epoch:
            ids = rng.permutation(split)
            for i in range(0, len(ids), 96):
                batch = ids[i : i + 96]
                step += 1
                _, _, ga, gb = loss(h[batch], x[batch], y[batch], A, B, norm, head)
                for p, g, m, v, rate in zip((A, B), (ga, gb), mom, var, (0.003, 0.015)):
                    m *= 0.9
                    m += 0.1 * g
                    v *= 0.999
                    v += 0.001 * g * g
                    p -= (
                        rate
                        * (m / (1 - 0.9**step))
                        / (np.sqrt(v / (1 - 0.999**step)) + 1e-8)
                    )
        scores = []
        hits = []
        for i in range(split, len(y), 96):
            batch = slice(i, i + 96)
            nll, correct, _, _ = loss(h[batch], x[batch], y[batch], A, B, norm, head)
            scores.extend(nll)
            hits.extend(correct)
        metric = float(np.mean(scores))
        report.append(
            dict(
                epoch=epoch, validation_loss=metric, token_accuracy=float(np.mean(hits))
            )
        )
        if metric < best:
            best = metric
            selected = epoch
            lora99.save(dest, A / scale, B)
    return dict(
        train=len(lengths) - 64,
        validation=64,
        selected=selected,
        parameters=A.size + B.size,
        epochs=report,
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
