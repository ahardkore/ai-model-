"""Optional local question/passage cross-encoder. Download data only, never package code."""

from functools import lru_cache
from pathlib import Path
import hashlib, subprocess, tarfile, tempfile
import numpy as np

ROOT = Path(__file__).resolve().parent / "models/cross74"
URL = "https://registry.npmjs.org/kontexta-reranker-model/-/kontexta-reranker-model-1.1.0.tgz"
FILES = {
    "onnx/model.onnx": "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


def verify(folder):
    for name, digest in FILES.items():
        path = folder / Path(name).name
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Checksum mismatch: " + path.name)


def fetch():
    ROOT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        tmp = Path(d)
        archive = tmp / "model.tgz"
        subprocess.run(
            ["curl", "-fsSL", "--retry", "2", URL, "-o", str(archive)], check=True, timeout=900)
        with tarfile.open(archive) as tar:
            for name in FILES:
                data = tar.extractfile(
                    "package/models/Xenova/ms-marco-MiniLM-L-6-v2/" + name
                )
                (tmp / Path(name).name).write_bytes(data.read())
        verify(tmp)
        for name in FILES:
            p = tmp / Path(name).name
            p.replace(ROOT / p.name)
    load.cache_clear()


@lru_cache(1)
def load():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    verify(ROOT)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    net = ort.InferenceSession(
        str(ROOT / "model.onnx"), opts, providers=["CPUExecutionProvider"]
    )
    tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=384)
    return net, tokenizer


def scores(q, bodies):
    net, tok = load()
    out = []
    for item in tok.encode_batch([(q, b) for b in bodies]):
        inputs = dict(
            input_ids=[item.ids],
            attention_mask=[item.attention_mask],
            token_type_ids=[item.type_ids],
        )
        out.append(
            float(
                net.run(
                    None, {k: np.asarray(v, dtype=np.int64) for k, v in inputs.items()}
                )[0][0, 0]
            )
        )
    return np.asarray(out)


if __name__ == "__main__":
    fetch()
