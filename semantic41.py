"""Optional local MiniLM reranking of offline excerpts."""

from functools import lru_cache
import hashlib, subprocess, tempfile, tarfile
import numpy as np
import fetch20

MODEL = fetch20.ROOT.parent / "mini41.onnx"
SHA = "8199be6f699a395f99f89df973f9dc5285fbcfcdb2ae1a4e1201dab014f3d2a6"
URL = "https://registry.npmjs.org/tryaii-minilm-int8/-/tryaii-minilm-int8-1.0.0.tgz"


def verify(data):
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("MiniLM checksum mismatch")
    return data


def fetch():
    with tempfile.TemporaryDirectory() as folder:
        path = folder + "/model.tgz"
        subprocess.run(["curl", "-fsSL", URL, "-o", path], check=True, timeout=900)
        with tarfile.open(path) as f:
            MODEL.write_bytes(verify(f.extractfile("package/model.onnx").read()))


@lru_cache(1)
def load():
    import onnxruntime as ort
    from tokenizers import BertWordPieceTokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    net = ort.InferenceSession(
        verify(MODEL.read_bytes()), options, providers=["CPUExecutionProvider"]
    )
    vocab = fetch20.ROOT / "vocab.txt"
    if hashlib.sha256(vocab.read_bytes()).hexdigest() != fetch20.DIGESTS["vocab.txt"]:
        raise ValueError("Vocabulary mismatch")
    tokenizer = BertWordPieceTokenizer(str(vocab))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding()
    return net, tokenizer


def embed(texts):
    net, tok = load()
    batch = tok.encode_batch(texts)
    ids = np.array([x.ids for x in batch], dtype=np.int64)
    mask = np.array([x.attention_mask for x in batch], dtype=np.int64)
    x = net.run(
        None,
        dict(input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids)),
    )[0]
    v = (x * mask[:, :, None]).sum(1)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def rank(q, rows):
    if len(rows) < 2:
        return rows
    v = embed([q] + [body for _, body in rows])
    scores = v[1:] @ v[0] + 0.1 / (1 + np.arange(len(rows)))
    return [rows[i] for i in np.argsort(-scores)]


def manual(q):
    import evidence33

    return rank(q, evidence33.manual(q, limit=12))


def respond(q):
    try:
        rows = manual(q)
    except (ImportError, FileNotFoundError):
        return "Install MiniLM and its vocabulary per releases/v0.41/README.md."
    return (
        "\n\n".join(f"{ref}\n{text}" for ref, text in rows[:2])
        or "No matching manual excerpts."
    )


if __name__ == "__main__":
    fetch()
