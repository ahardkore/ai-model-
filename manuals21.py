"""Pinned Army manual corpus, training split and paragraph retrieval."""

import gzip, hashlib, json, re, sys, tarfile, sqlite3, subprocess
from pathlib import Path
from functools import lru_cache

REV = "859edecaa148a82f42e02bc6e6200b4e02fe68dd"
URL = "https://codeload.github.com/kevinvwong/APD/tar.gz/" + REV
SHA = "356085295757a838c2a0dfab8fbb9749cfebf7680f20892c529fd2521b2d68ea"
FILES = {
    "ARN35076-FM_7-0-000-WEB-1.md": "FM 7-0",
    "ARN43044-FM_6-22-002-WEB-5.md": "FM 6-22",
    "ARN43687-FM_1-000-WEB-2.md": "FM 1",
    "ARN44522-FM_7-22-002-WEB-7.md": "FM 7-22",
}
ROOT = Path(__file__).resolve().parent / "releases/v0.21"
DATA = ROOT / "passages.json.gz"


def paragraphs(text):
    for block in re.split(r"\n\s*\n|\n(?=[+*]*(?:\d+|[A-Z])-\d+\.\s)|\n(?=#)", text):
        lines = [
            s.strip(" #*+")
            for s in block.splitlines()
            if not re.search(r"[\x00-\x08\x0b-\x1f]|https?://|\.{5}|\|", s)
        ]
        body = " ".join(" ".join(lines).replace("**", "").split())
        if len(body) < 75 or len(re.findall("[a-z]", body)) < len(body) * 0.42:
            continue
        tokens = body.split()
        for i in range(0, len(tokens), 160):
            chunk = " ".join(tokens[i : i + 160])
            if len(chunk) >= 75:
                yield chunk


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "apd21.tgz"
    if not archive.exists():
        subprocess.run(["curl", "-fsSL", URL, "-o", str(archive)], check=True, timeout=900)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected source archive")
    data = []
    seen = set()
    report = {}
    with tarfile.open(archive) as tar:
        for name, manual in FILES.items():
            raw = tar.extractfile(f"APD-{REV}/fm-md/" + name).read()
            counts = {"train": 0, "valid": 0, "sha256": hashlib.sha256(raw).hexdigest()}
            for body in paragraphs(raw.decode()):
                key = " ".join(re.findall("[a-z]+", body.lower()))
                if key in seen:
                    continue
                seen.add(key)
                split = (
                    "valid"
                    if int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10 == 0
                    else "train"
                )
                counts[split] += 1
                data.append((manual, body, split))
            report[manual] = counts
    for split in ("train", "valid"):
        (folder / (split + ".txt")).write_text(
            "".join(body + "\n" for _, body, s in data if s == split)
        )
    DATA.write_bytes(
        gzip.compress(json.dumps(data, ensure_ascii=False).encode(), mtime=0)
    )
    (ROOT / "sources.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


@lru_cache(1)
def index():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("create virtual table passages using fts5(manual unindexed,body)")
    db.executemany(
        "insert into passages values(?,?)",
        [(m, b) for m, b, _ in json.loads(gzip.decompress(DATA.read_bytes()))],
    )
    db.commit()
    return db


def respond(q):
    stop = set(
        "who what when where why how the a and is are do does of to for in on an about explain define it".split()
    )
    tokens = list(
        dict.fromkeys(w for w in re.findall(r"\w+", q.casefold()) if w not in stop)
    )[:12]
    if not tokens:
        return "Use /manual followed by a topic or question."
    for op in (" AND ", " OR "):
        rows = (
            index()
            .execute(
                "select manual,body,rowid from passages where passages match ? order by rank limit 2",
                (op.join('"' + w + '"' for w in tokens),),
            )
            .fetchall()
        )
        if rows:
            return "\n\n".join(f"{m} · excerpt {i}\n{body}" for m, body, i in rows)
    return "No matching manual passages."


if __name__ == "__main__":
    build(Path(sys.argv[1]))
