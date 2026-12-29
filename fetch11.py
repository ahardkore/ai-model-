"""Reassemble an optional pinned Qwen 2.5 Coder 1.5B Q4_K_M GGUF. Data only."""

from concurrent.futures import ThreadPoolExecutor
import hashlib, json, subprocess, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REVISION = "1d1685cdfebf50ea2cef53441d99fee56f78ae0b"
SPEC = json.loads((ROOT / "releases/v0.11/coder.json").read_text())
MODEL = ROOT / "models" / SPEC["file"]


def fetch():
    with tempfile.TemporaryDirectory(dir=MODEL.parent) as folder:

        def download(part):
            path = Path(folder) / Path(part["name"]).name
            url = (
                "https://api.github.com/repos/lucavirtuoso/labs-ai-models/contents/"
                + part["name"]
                + "?ref="
                + REVISION
            )
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "2",
                    "--max-time",
                    "100",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    url,
                    "-o",
                    str(path),
                ],
                check=True,
            timeout=900,
            )
            if path.stat().st_size != part["size"]:
                raise ValueError("Incomplete " + part["name"])
            return path

        combined = Path(folder) / "combined"
        digest = hashlib.sha256()
        with ThreadPoolExecutor(4) as pool, combined.open("wb") as out:
            for part in pool.map(download, SPEC["parts"]):
                with part.open("rb") as f:
                    while data := f.read(1048576):
                        out.write(data)
                        digest.update(data)
                part.unlink()
        if digest.hexdigest() != SPEC["sha256"]:
            raise ValueError("Model checksum mismatch")
        combined.replace(MODEL)
        print(MODEL)


if __name__ == "__main__":
    fetch()
