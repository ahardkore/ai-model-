"""Maintainers only: fetch raw snapshots for a rebuild or a benchmark rerun."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import tarfile


def fetch(root, names):
    sources = json.loads(Path("releases/v0.8/sources.json").read_text())
    root.mkdir(parents=True, exist_ok=True)
    for name in names or sources:
        meta = sources[name]
        dest = root / name
        if not dest.exists():
            temp = dest.with_suffix(dest.suffix + ".partial")
            subprocess.run(
                [
                    "curl",
                    "--retry",
                    "2",
                    "-fsSL",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    "-o",
                    str(temp),
                    meta["url"],
                ],
                check=True,
            timeout=900,
            )
            path = temp
        else:
            path = dest
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != meta["sha256"]:
            raise ValueError(
                f'{name}: expected {meta["sha256"]}, got {digest}. Check upstream revisions and licensing before rebuilding.'
            )
        if path != dest:
            path.replace(dest)
        if name.endswith(".tgz") or name == "algorithm":
            with tarfile.open(dest) as archive:
                for member in archive:
                    if not member.isfile():
                        continue
                    target = (root / member.name).resolve()
                    if not target.is_relative_to(root.resolve()):
                        raise ValueError("Unexpected archive path")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(member) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)
        print(name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    fetch(args.directory, args.names)
