"""Score each of the leading paragraphs independently before comparing their answers."""

import numpy as np
import paragraph83, hybrid92, rank93, select65, cross74, adapt99


def retrieve(path, session, q, *, status=None):
    lex = paragraph83.candidates(path, session, q)
    try:
        dense = hybrid92.dense(path, session, q)
    except (FileNotFoundError, ImportError):
        dense = []
    if dense:
        rows, x = rank93.features(q, lex, dense)
        pred = select65.predict(x, rank93.load())
        ordered = [rows[i] for i in np.argsort(-pred)]
        pool = list(dict.fromkeys(lex[:8] + [r for r, _ in dense[:8]] + ordered[:6]))
        prior = {r: 0.25 * s for r, s in zip(rows, pred, strict=False)}
    else:
        pool = lex[:12]
        prior = {}
    if not pool:
        return []
    try:
        cross = cross74.scores(q, [r[-1] for r in pool])
        if status is not None:
            status["indexed"] = bool(dense)
    except (FileNotFoundError, ImportError):
        cross = -np.arange(len(pool), dtype=float)
    ranked = sorted(
        ((float(score + prior.get(r, 0)), r) for r, score in zip(pool, cross, strict=False)),
        key=lambda item: -item[0],
    )
    return [
        (s, (name, f"book {num} · {label} #{seq}", body))
        for s, (name, num, seq, label, body) in ranked[:6]
    ]


def read(q, ranked):
    candidates = []
    for score, row in ranked[:3]:
        original, hits, x = adapt99.candidates(q, [row])
        hit = original
        confidence = -1.0
        reader = 0.0
        if hits:
            values = select65.predict(x, adapt99.load())
            i = int(values.argmax())
            hit = hits[i]
            confidence = float(values[i])
            reader = float(x[i, 0])
        if hit:
            candidates.append((hit, score, confidence, reader))
    return candidates


def choose(candidates):
    if candidates:
        return max(candidates, key=lambda item: item[1] + 0.4 * item[3])[0]
