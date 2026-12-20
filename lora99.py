"""Rank-eight residual on the final Qwen3 MLP down projection."""

from pathlib import Path
import json, hashlib, random
import numpy as np
import qwen09, compare89
from train06 import normalize

MODEL = Path(__file__).with_name("models") / "Grove-Short-v0.99.gguf"


def cases(folder, training):
    spec = json.loads(Path("releases/v0.8/sources.json").read_text())
    name = "nqtrain" if training else "nqdev"
    raw = (folder / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec[name]["sha256"]:
        raise ValueError(name)
    rows = {}
    for line in raw.splitlines():
        r = json.loads(line)
        q = r["question"].strip().rstrip("?") + "?"
        answers = [a.strip() for a in r["answer"] if normalize(a)]
        if answers and len(q) <= 180:
            rows.setdefault(normalize(q), (q, answers))
    items = list(rows.values())
    random.Random(1999).shuffle(items)
    return items


def messages(q):
    return [
        dict(role="system", content=compare89.PROFILE),
        dict(role="user", content=q),
    ]


def encode(engine, q, a):
    prompt = engine.tokenize(
        qwen09.prompt(messages(q)).encode(), add_bos=False, special=True
    )
    target = engine.tokenize(a.encode(), add_bos=False) + [engine.token_eos()]
    return prompt + target[:-1], target


def save(path, A, B):
    import gguf

    writer = gguf.GGUFWriter(str(path), "qwen3")
    writer.add_type(gguf.GGUFType.ADAPTER)
    writer.add_string("adapter.type", "lora")
    writer.add_float32("adapter.lora.alpha", float(len(A)))
    for suffix, block in [("a", A), ("b", B)]:
        writer.add_tensor(
            "blk.27.ffn_down.weight.lora_" + suffix,
            np.ascontiguousarray(block, dtype=np.float32),
        )
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


def load(path):
    from llama_cpp import Llama

    return Llama(
        model_path=str(qwen09.QWEN),
        n_ctx=1024,
        n_threads=2,
        n_threads_batch=2,
        verbose=False,
        lora_path=str(path) if path else None,
    )
