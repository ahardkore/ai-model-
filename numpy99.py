"""Independent CPU forward pass for Grove's Qwen3 Q4_K_M checkpoint. No KV cache."""

import numpy as np


def norm(x, scale, eps):
    return x / np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps) * scale


def rope(x, base):
    half = x.shape[-1] // 2
    phase = np.arange(len(x), dtype=np.float32)[:, None, None] * base ** (
        -np.arange(half, dtype=np.float32) / half
    )
    c, s = np.cos(phase), np.sin(phase)
    a, b = np.split(x, 2, axis=-1)
    return np.concatenate((a * c - b * s, b * c + a * s), axis=-1)


def attention(q, k, v):
    groups = q.shape[1] // k.shape[1]
    scores = (
        q.transpose(1, 0, 2)
        @ np.repeat(k, groups, axis=1).transpose(1, 2, 0)
        / np.sqrt(np.float32(q.shape[-1]))
    )
    scores[:, *np.triu_indices(len(q), 1)] = -np.inf
    p = np.exp(scores - scores.max(-1, keepdims=True))
    p /= p.sum(-1, keepdims=True)
    return (
        (p @ np.repeat(v, groups, axis=1).transpose(1, 0, 2))
        .transpose(1, 0, 2)
        .reshape(len(q), -1)
    )


def forward(path, batch, override=None, *, tap=None):
    import gguf

    reader = gguf.GGUFReader(str(path))
    weights = {t.name: t for t in reader.tensors}

    def field(name):
        return reader.fields["qwen3." + name].contents()

    def weight(key, rows=slice(None)):
        t = weights[key + ".weight"]
        return gguf.dequantize(t.data[rows], t.tensor_type)

    if override is not None:
        weight = override
    eps = field("attention.layer_norm_rms_epsilon")
    dim = field("attention.key_length")
    base = field("rope.freq_base")
    lengths = list(map(len, batch))
    bounds = np.cumsum([0] + lengths)
    x = weight("token_embd", np.concatenate(batch))
    for i in range(field("block_count")):

        def w(key):
            return weight(f"blk.{i}." + key)

        h = norm(x, w("attn_norm"), eps)

        def project(key):
            return (h @ w("attn_" + key).T).reshape(len(x), -1, dim)

        q = norm(project("q"), w("attn_q_norm"), eps)
        k = norm(project("k"), w("attn_k_norm"), eps)
        v = project("v")
        attended = np.concatenate(
            [
                attention(rope(q[a:b], base), rope(k[a:b], base), v[a:b])
                for a, b in zip(bounds, bounds[1:])
            ]
        )
        x = x + attended @ w("attn_output").T
        h = norm(x, w("ffn_norm"), eps)
        gate = h @ w("ffn_gate").T
        intermediate = (gate / (1 + np.exp(-np.clip(gate, -80, 80)))) * (
            h @ w("ffn_up").T
        )
        x = x + intermediate @ w("ffn_down").T
    if tap is not None:
        return tap(intermediate, x, bounds)
    last = norm(x[bounds[1:] - 1], weight("output_norm"), eps)
    return np.concatenate(
        [
            last @ weight("token_embd", slice(i, i + 2048)).T
            for i in range(0, len(weights["token_embd.weight"].data), 2048)
        ],
        axis=1,
    )
