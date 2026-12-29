"""Fetch the comparison artifact only; never register a chat backend."""

import hashlib, json, subprocess, sys, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

BASE = "https://api.github.com/repos/Arp1tMoga/LFM2.5-2.6B-GGUF/contents/"
REV = "27eee858e416a7dd2ab267486201dfe7cc53811f"
SHA = "a247afd6414918eac8e520a9e6137dc271235461ecbe1180462221d5b8d40b03"


def verify(path):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            raise ValueError("Model checksum mismatch")


def fetch(path):
    if path.exists():
        return verify(path)
    spec = json.loads(
        Path(__file__)
        .with_name("releases")
        .joinpath("v0.99-general/manifest.json")
        .read_text()
    )
    with tempfile.TemporaryDirectory(dir=path.parent) as d:

        def download(i):
            name = f"LFM2.5-2.6B-QAD-Q4_0.gguf.part{i:03d}"
            part = Path(d) / name
            subprocess.run(
                [
                    "curl",
                    "--http1.1",
                    "--retry-all-errors",
                    "-fsSL",
                    "--retry",
                    "2",
                    "--max-time",
                    "120",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    BASE + name + "?ref=" + REV,
                    "-o",
                    str(part),
                ],
                check=True,
            timeout=900,
            )
            with part.open("rb") as stream:
                if (
                    hashlib.file_digest(stream, "sha256").hexdigest()
                    != spec["chunks"][i]["sha256"]
                ):
                    raise ValueError(name)
            return part

        tmp = Path(d) / "model"
        import shutil

        with ThreadPoolExecutor(2) as pool, tmp.open("wb") as out:
            for p in pool.map(download, range(17)):
                with p.open("rb") as f:
                    shutil.copyfileobj(f, out)
                p.unlink()
        verify(tmp)
        tmp.replace(path)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
