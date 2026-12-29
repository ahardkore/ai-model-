"""External title-to-year check and change count on existing NQ development slice."""

import json, sys, hashlib, yaml, subprocess
from collections import Counter
from pathlib import Path
import bio29

REV = "869220c8d07fd1edbe61c100219e636d08aa97a8"
SHA = "b6ef36e1dae80227010a6844c53493fa4f66422c22a183fec9eadc2082ffb0f8"


def run(path, nq):
    if not bio29.INDEX.exists():
        raise FileNotFoundError("Run build29.py")
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                f"https://api.github.com/repos/unitedstates/congress-legislators/contents/legislators-historical.yaml?ref={REV}",
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Reference digest mismatch")
    counts = Counter()
    seen = set()
    for r in yaml.load(path.read_bytes(), Loader=yaml.CSafeLoader):
        title = r["id"].get("wikipedia")
        date = r.get("bio", {}).get("birthday")
        if not title or not date or title in seen:
            counts["excluded"] += 1
            continue
        seen.add(title)
        answer = bio29.lookup("What year was " + title + " born?")
        counts["total"] += 1
        if not answer:
            counts["missing"] += 1
        elif answer[0] == str(date)[:4]:
            counts["correct"] += 1
        else:
            counts["disagreed"] += 1
    questions = [
        json.loads(line)["question"] for line in nq.read_text().splitlines()[1000:]
    ]
    return dict(
        legislators=counts,
        nq_total=len(questions),
        nq_matches=sum(bool(bio29.lookup(q)) for q in questions),
    )


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
