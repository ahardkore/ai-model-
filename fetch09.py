"""Fetch pinned data only (no npm scripts). Keep GGUF outside source control."""

import hashlib, json, subprocess, tarfile, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
QWEN = ROOT / "models/Qwen3-0.6B-Q4_K_M.gguf"


def fetch():
    spec = json.loads((ROOT / "releases/v0.9/qwen.json").read_text())["model"]
    with tempfile.TemporaryDirectory(dir=QWEN.parent) as temp:
        path = Path(temp) / "model"
        pkg = Path(temp) / "part.tgz"
        total = hashlib.sha256()
        with path.open("wb") as dest:
            for part in spec["parts"]:
                name = part["npmPackage"]
                url = f"https://registry.npmjs.org/{name}/-/{name}-{part['npmVersion']}.tgz"
                subprocess.run(["curl", "--retry", "2", "-fsSL", url, "-o", str(pkg)], check=True, timeout=900)
                digest = hashlib.sha256()
                with tarfile.open(pkg) as archive, archive.extractfile(
                    "package/artifacts/weights.part"
                ) as stream:
                    while block := stream.read(1024 * 1024):
                        digest.update(block)
                        total.update(block)
                        dest.write(block)
                if digest.hexdigest() != part["sha256"]:
                    raise ValueError(name)
        if total.hexdigest() != spec["sha256"]:
            raise ValueError("GGUF checksum mismatch")
        path.replace(QWEN)
        print(QWEN)


if __name__ == "__main__":
    fetch()
