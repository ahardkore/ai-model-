"""Paired Q4_K_M vs BF16 checkpoint diagnostic with shared FP32 operations."""

from pathlib import Path
import hashlib, json, sys
import numpy as np
from tokenizers import Tokenizer
import gguf, qwen09, numpy99, truth99
from benchmark09 import tally
from collections import Counter


def verify(path, sha):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
            raise ValueError(path)


def weights(path):
    verify(path, "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b")
    with path.open("rb") as f:
        n = int.from_bytes(f.read(8), "little")
        meta = json.loads(f.read(n))

    def raw(key):
        t = meta[key + ".weight"]
        assert t["dtype"] == "BF16"
        return np.memmap(
            path,
            dtype="<u2",
            mode="r",
            offset=n + 8 + t["data_offsets"][0],
            shape=tuple(t["shape"]),
        )

    assert np.array_equal(raw("lm_head"), raw("model.embed_tokens"))
    names = {"output_norm": "model.norm", "token_embd": "model.embed_tokens"}
    layer = {
        "attn_norm": "input_layernorm",
        "ffn_norm": "post_attention_layernorm",
        "attn_output": "self_attn.o_proj",
    }
    for key in ("q", "k", "v"):
        layer["attn_" + key] = "self_attn." + key + "_proj"
    for key in ("q", "k"):
        layer["attn_" + key + "_norm"] = "self_attn." + key + "_norm"
    for key in ("up", "down", "gate"):
        layer["ffn_" + key] = "mlp." + key + "_proj"
    for i in range(28):
        for key, value in layer.items():
            names[f"blk.{i}.{key}"] = f"model.layers.{i}.{value}"

    def get(key, rows=slice(None)):
        return (raw(names[key])[rows].astype("<u4") << 16).view("<f4")

    return get


def run(folder, data, start, count):
    get = weights(folder / "model.safetensors")
    file = folder / "tokenizer.json"
    verify(file, "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4")
    tok = Tokenizer.from_file(str(file))
    reader = gguf.GGUFReader(str(qwen09.QWEN))
    cos = []
    identical = 0
    for t in reader.tensors:
        rows = slice(None, None, max(1, len(t.data) // 64))
        x = gguf.dequantize(t.data[rows], t.tensor_type)
        y = get(t.name[:-7], rows)
        assert x.shape == y.shape
        cos.append(float((x * y).sum() / (np.linalg.norm(x) * np.linalg.norm(y))))
        identical += np.array_equal(x, y)
    print("min cosine", min(cos), "identical", identical, file=sys.stderr)
    if min(cos) < 0.9:
        raise ValueError("Mismatched checkpoints")
    model = qwen09.load()
    batch = []
    gold = []
    try:
        labels = [tok.token_to_id(c) for c in "AB"]
        for q, opts, y in truth99.sample(data, start, count):
            gold.append(y)
            for order in (opts, opts[::-1]):
                text = qwen09.question_prompt(q, order)
                ids = tok.encode(text, add_special_tokens=False).ids
                assert ids == model.tokenize(text.encode(), add_bos=False, special=True)
                batch.append(ids)
    finally:
        model.close()

    def predict(provider):
        out = numpy99.forward(qwen09.QWEN, batch, provider)
        assert np.isfinite(out).all()
        pairs = out[:, labels].reshape(-1, 2, 2)
        return (
            out.argmax(1),
            pairs[:, 0].argmax(1),
            pairs[:, 1, ::-1].argmax(1),
            (pairs[:, 0] + pairs[:, 1, ::-1]).argmax(1),
        )

    a, b = predict(None), predict(get)
    results = dict(
        start=start,
        count=count,
        matched_prompts=len(batch),
        min_weight_cosine=min(cos),
        tensors=len(cos),
        identical_samples=identical,
        token_agreement=int((a[0] == b[0]).sum()),
    )
    for key, left, right in zip(("forward", "reverse", "mirrored"), a[1:], b[1:]):
        report = results[key] = Counter()
        for i, j, y in zip(left, right, gold):
            tally(report, i == y, j == y)
    return results


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
