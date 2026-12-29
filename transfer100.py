"""Semantic answer transfer from the installed NQ training bank, not a passage quote."""

import re
import dense28, dense64, semantic41, select65, packs08

MIN_SCORE = 0.0
from train06 import normalize


def pick(db, q):
    digest = dense28.version(db)
    if not digest or not dense64.INDEX.is_file():
        return
    if dense28.load(dense64.INDEX, dense64.INDEX.stat().st_mtime_ns)[0] != digest:
        return
    neighbors = dense64.search(db, semantic41.embed([q])[0])
    items = [
        (row, sim)
        for row, sim in neighbors
        if normalize(row["subject"]) != normalize(q)
    ][:16]
    if not items:
        return
    rows, sims = zip(*items, strict=False)
    scores = select65.predict(select65.features(q, rows, sims))
    i = int(scores.argmax())
    row = rows[i]
    return row["value"], row["subject"], float(scores[i]), float(sims[i])


def answer(path, q):
    if (
        not dense64.INDEX.is_file()
        or not 10 <= len(q) <= 200
        or not re.match(
            r"^(?:who|what|where|when|which|how many|how much|in what|in which)\b",
            q,
            re.I,
        )
    ):
        return
    try:
        with packs08.connect(path) as db:
            hit = pick(db, q)
    except (ImportError, FileNotFoundError):
        return
    if hit and hit[2] >= MIN_SCORE:
        return f"{hit[0]}\nRelated Natural Questions training example · {hit[1]}"
