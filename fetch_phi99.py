"""Isolated benchmark artifact, never registered as a Grove backend."""

from pathlib import Path
import sys, hashlib, json, subprocess, shutil
from concurrent.futures import ThreadPoolExecutor

REV = "5b4be356017f1c27c4604d585ce362c4d137ea2a"
BASE = "https://api.github.com/repos/aahrong/phi-3.5-mini-gguf/"


def fetch(folder):
    import py7zr

    folder.mkdir(parents=True, exist_ok=True)
    tree = json.loads(
        subprocess.check_output(["curl", "-fsSL", BASE + "git/trees/" + REV], timeout=900)
    )
    if tree.get("sha") != REV or len(tree.get("tree", [])) != 91:
        raise ValueError("Unexpected benchmark repository tree")

    def part(row):
        name = row["path"]
        p = folder / Path(name).name

        def valid():
            return (
                p.is_file()
                and hashlib.sha1(
                    f"blob {row['size']}\0".encode() + p.read_bytes()
                ).hexdigest()
                == row["sha"]
            )

        if not valid():
            subprocess.run(
                [
                    "curl",
                    "--http1.1",
                    "--retry",
                    "3",
                    "--retry-all-errors",
                    "-fsSLH",
                    "Accept: application/vnd.github.raw+json",
                    BASE + "contents/" + name + "?ref=" + REV,
                    "-o",
                    str(p),
                ],
                check=True,
            timeout=900,
            )
        if not valid():
            raise ValueError(name)
        return p

    archive = folder / "weights.7z"
    with ThreadPoolExecutor(4) as pool, archive.open("wb") as stream:
        for p in pool.map(part, tree["tree"]):
            with p.open("rb") as f:
                shutil.copyfileobj(f, stream)
    with py7zr.SevenZipFile(archive) as z:
        print(z.getnames())
        if z.getnames() != ["Phi-3.5-mini-instruct.Q4_K_M.gguf"]:
            raise ValueError("Unexpected benchmark archive members")
        z.extractall(path=folder)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
