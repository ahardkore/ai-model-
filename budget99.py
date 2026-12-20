"""Compare direct vs checkpoint generation prefix. Retain only aggregate metrics."""

import json, sys, time
from collections import Counter
from pathlib import Path
import general99, parity99
from compare89 import cases, PROFILE, normalize, tally


def final(text):
    _, sep, answer = text.partition("</think>")
    return answer.strip() if sep else ""


def run(data, path, start, count, limit):
    rows = cases(data)[start : start + count]
    if len(rows) != count or start < 0 or count <= 0:
        raise ValueError("Invalid range")
    engine = general99.load(path)
    stats = Counter()
    exact = Counter()
    contains = Counter()
    clock = time.monotonic()
    try:
        for q, ref in rows:
            messages = [
                dict(role="system", content=PROFILE),
                dict(role="user", content=q),
            ]
            old = general99.complete(engine, messages)
            text = parity99.render(engine.metadata["tokenizer.chat_template"], messages)
            ids = [engine.token_bos()] + engine.tokenize(
                text.encode(), add_bos=False, special=True
            )
            if len(ids) + limit > engine.n_ctx():
                raise ValueError("Context too small")
            engine.reset()
            engine._ctx.kv_cache_clear()
            out = engine(ids, max_tokens=limit, temperature=0, stop=["<|im_end|>"])
            choice = out["choices"][0]
            new = final(choice["text"])
            stats["length_limit"] += choice["finish_reason"] == "length"
            stats["nonempty_final"] += bool(new)
            stats["generated_tokens"] += out["usage"]["completion_tokens"]
            a, b, r = map(normalize, (old, new, ref))
            tally(exact, a == r, bool(new) and b == r)
            tally(contains, f" {r} " in f" {a} ", bool(new) and f" {r} " in f" {b} ")
    finally:
        engine.close()
    return dict(
        start=start,
        count=count,
        limit=limit,
        exact=exact,
        contains=contains,
        native=stats,
        seconds=round(time.monotonic() - clock, 2),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), Path(sys.argv[2]), *map(int, sys.argv[3:])), indent=2
        )
    )
