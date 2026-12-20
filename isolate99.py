"""Factorial routing/retrieval diagnostic with identical short-answer profiles."""

from pathlib import Path
import sys, json, tempfile
from collections import Counter
import context99, teacher11, fetch11
from compare89 import cases, normalize, PROFILE, Assistant, tally


def run(data, start, count):
    rows = cases(data)[start : start + count]
    if len(rows) != count or count <= 0 or start < 0:
        raise ValueError("Bad range")
    scores = {k: Counter() for k in ("raw", "chat", "retrieval", "full")}
    diagnostic = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        app = Assistant(
            dict(
                profiles={"Short": PROFILE, "Reference QA": PROFILE},
                models={teacher11.NAME: str(fetch11.MODEL)},
                packs_db=Path(tmp) / "packs",
                index=False,
            ),
            Path(tmp) / "db",
        )
        app.load_engine(teacher11.NAME)
        engine = app.engine
        try:
            for i, (q, ref) in enumerate(rows):
                msg = [
                    dict(role="system", content=PROFILE),
                    dict(role="user", content=q),
                ]
                engine.reset()
                raw = teacher11.complete(engine, msg)
                engine.reset()
                route, chat = app.ask(q, "base" + str(i), teacher11.NAME, "Short")
                hit = context99.retrieve(q)
                engine.reset()
                retrieval = (
                    teacher11.complete(engine, context99.augment(msg, hit))
                    if hit
                    else raw
                )
                engine.reset()
                fullroute, full = app.ask(
                    q, "ref" + str(i), teacher11.NAME, "Reference QA"
                )
                if fullroute.startswith("Reference QA ·"):
                    full = full.rsplit("\n\nReference consulted: ", 1)[0]
                diagnostic["specialist"] += route != teacher11.NAME
                diagnostic["retrieved"] += bool(hit)
                diagnostic["raw_chat_identical"] += raw == chat
                diagnostic["retrieval_full_identical"] += retrieval == full
                for k, v in zip(scores, (raw, chat, retrieval, full)):
                    a, r = normalize(v), normalize(ref)
                    scores[k]["exact"] += a == r
                    scores[k]["contains"] += f" {r} " in f" {a} "
        finally:
            engine.close()
    return dict(start=start, count=count, scores=scores, diagnostic=diagnostic)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
