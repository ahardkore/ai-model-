"""Join pinned WikiBio data parts, without executing repository code."""

import subprocess, sys, hashlib, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REV = "d0d6c789815142dcfb88a97f9fe9ed3dcd02ffcd"
BASE = (
    "https://api.github.com/repos/DavidGrangier/wikipedia-biography-dataset/contents/"
)
SHA = "0de0fef4cc6c9182138939134b81b6ac33ffbc989b6d23a2d9ef1e50c49b8032"


def verify(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("WikiBio archive checksum mismatch")


def fetch(target):
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:

        def part(i):
            f = Path(tmp) / str(i)
            url = BASE + f"wikipedia-biography-dataset.z{i:02d}?ref=" + REV
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "2",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    url,
                    "-o",
                    str(f),
                ],
                check=True,
            timeout=900,
            )
            if f.stat().st_size != (20971520 if i < 15 else 19425904):
                raise ValueError("Incomplete part")
            return f

        out = Path(tmp) / "joined"
        with ThreadPoolExecutor(4) as pool, out.open("wb") as stream:
            for path in pool.map(part, range(16)):
                data = path.read_bytes()
                stream.write(data)
                path.unlink()
        verify(out)
        out.replace(target)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
