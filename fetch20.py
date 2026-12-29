"""Optional MobileBERT data only. No upstream code needed."""

from pathlib import Path
import hashlib, subprocess, tempfile

ROOT = Path(__file__).resolve().parent / "models/mobile20"
BASE = "https://api.github.com/repos/cppxaxa/py_mobilebert_qa_pretrained/contents/"
REV = "fc995d29b31246f014321d3090c11977cd588c1e"
MODEL = "mobilebert_float_20191023.tflite"
DIGESTS = {
    MODEL: "883bf5d40f0b0ae435326bb21ed0f4c9004b22c3fd1539383fd16d68623696dd",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}


def verify(folder):
    for name, digest in DIGESTS.items():
        with (folder / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Checksum mismatch: " + name)


def fetch():
    ROOT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        for name in DIGESTS:
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "2",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    BASE + name + "?ref=" + REV,
                    "-o",
                    str(folder / name),
                ],
                check=True,
            timeout=900,
            )
        verify(folder)
        for name in DIGESTS:
            (folder / name).replace(ROOT / name)


if __name__ == "__main__":
    fetch()
