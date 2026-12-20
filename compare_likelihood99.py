import json, sys, time
from collections import Counter
from pathlib import Path
import numpy as np
from llama_cpp import Llama
import truth99, qwen09, teacher11, fetch11, likelihood99
from benchmark09 import tally


def run(path, start, count, model):
    mod, file = {"small": (qwen09, qwen09.QWEN), "coder": (teacher11, fetch11.MODEL)}[
        model
    ]
    engine = Llama(
        model_path=str(file),
        logits_all=True,
        n_ctx=512,
        n_batch=256,
        n_threads=2,
        n_threads_batch=2,
        verbose=False,
    )
    report = {k: Counter() for k in ["sum", "mean", "relative", "relative_mean"]}
    clock = time.monotonic()
    try:
        for q, answers, y in truth99.sample(path, start, count):
            base = (
                mod.predict(engine, q, answers)
                if model == "small"
                else int(mod.logits(engine, q, answers).argmax())
            )
            scores = []
            for a in answers:
                lp = likelihood99.score(engine, mod.prompt, q, a)
                prior = likelihood99.score(engine, mod.prompt, "What is the answer?", a)
                scores.append(
                    [lp.sum(), lp.mean(), (lp - prior).sum(), (lp - prior).mean()]
                )
            for stats, pred in zip(report.values(), np.argmax(scores, axis=0)):
                tally(stats, base == y, pred == y)
    finally:
        engine.close()
    return dict(
        model=model,
        start=start,
        seconds=round(time.monotonic() - clock, 2),
        paired=report,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]),
            indent=2,
        )
    )
