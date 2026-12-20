"""Paired free-response chat evaluation on fixed external trivia questions."""

import json, random, sys, time, hashlib, tempfile, re
from collections import Counter
from pathlib import Path
from assistant import Assistant
import teacher11, qwen09, fetch09, fetch11
from train06 import normalize
from benchmark09 import tally

PROFILE = "Answer the question with only the short answer, no explanation. Use a name, number or brief phrase."


def cases(path):
    raw = path.read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "257acd06d43bec6f77ae2d7ec4820988de85c673b7f2f4c1cf63aad2d1f169fc"
    ):
        raise ValueError("Unexpected general trivia file")
    items = {}
    for row in json.loads(raw):
        q = row["question"].strip()
        a = row["answer"].strip()
        if (
            not q.endswith("?")
            or not re.match(r"^(who|what|where|when|which|how) ", q, re.I)
            or not 1 <= len(normalize(a).split()) <= 5
            or len(q) > 220
        ):
            continue
        items.setdefault(normalize(q), (q, a))
    rows = list(items.values())
    random.Random(89).shuffle(rows)
    return rows


def run(path, start, count):
    rows = cases(path)
    sample = rows[start : start + count]
    if len(sample) != count or start < 0 or count < 1:
        raise ValueError("Invalid range")
    report = dict(eligible=len(rows), start=start, count=count, models={})
    scores = []
    with tempfile.TemporaryDirectory() as d:
        models = {qwen09.NAME: str(fetch09.QWEN), teacher11.NAME: str(fetch11.MODEL)}
        app = Assistant(
            dict(
                models=models,
                profiles={"Short": PROFILE},
                index=False,
                packs_db=Path(d) / "packs.db",
            ),
            Path(d) / "chat.db",
        )
        for name in ["Local tools", *models]:
            hits = []
            routes = Counter()
            elapsed = []
            contained = 0
            if name in models:
                app.load_engine(name)
            for i, (q, a) in enumerate(sample):
                t = time.monotonic()
                route, answer = app.ask(q, f"{name}-{i}", name, "Short")
                elapsed.append(time.monotonic() - t)
                routes[route] += 1
                pred = normalize(answer)
                ref = normalize(a)
                hits.append(pred == ref)
                contained += f" {ref} " in f" {pred} "
            scores.append(hits)
            report["models"][name] = dict(
                correct=sum(hits),
                contains=contained,
                routes=routes,
                seconds=round(sum(elapsed), 2),
            )
            if app.engine is not None:
                app.engine.close()
                app.engine = app.loaded = None
    paired = Counter()
    for a, b in zip(*scores[1:]):
        tally(paired, a, b)
    report["small_vs_coder"] = paired
    return report


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
