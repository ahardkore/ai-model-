"""Local MiniLM index keyed by normalized NQ question, not database row ID."""

from pathlib import Path
import sys
import numpy as np
import dense28, semantic41, packs08

INDEX = Path(__file__).resolve().parent / "models/nq64.npz"


def build(db, path=INDEX):
    digest = dense28.version(db)
    if not digest:
        raise ValueError("Install nq first")
    rows = sorted(
        db.execute("select s,subject from facts where pack='nq' order by rowid"),
        key=lambda r: len(r[1]),
    )
    vectors = np.concatenate(
        [
            semantic41.embed([q for _, q in rows[i : i + 48]])
            for i in range(0, len(rows), 48)
        ]
    )
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as f:
        np.savez(
            f, sha=digest, keys=np.array([s.encode() for s, _ in rows]), matrix=vectors
        )
    tmp.replace(path)
    dense28.load.cache_clear()
    return vectors.shape


def search(db, vector, path=INDEX):
    digest, keys, matrix = dense28.load(path, path.stat().st_mtime_ns)
    if digest != dense28.version(db):
        raise ValueError("Rebuild the MiniLM index for this NQ pack")
    scores = matrix @ vector
    ids = np.argsort(-scores, kind="stable")[:40]
    names = [keys[i].decode() for i in ids]
    rows = db.execute(
        "select * from facts where pack='nq' and s in ("
        + ",".join("?" * len(names))
        + ")",
        names,
    )
    by_key = {r["s"]: r for r in rows}
    return [(by_key[name], scores[i]) for name, i in zip(names, ids, strict=False) if name in by_key]


if __name__ == "__main__":
    with packs08.connect(sys.argv[1] if len(sys.argv) > 1 else packs08.DEFAULT) as db:
        print(build(db))


def pool(db, q, rows, passages):
    import fact48

    base, boost, quotes = fact48.signals(q, rows, passages)
    scores = base + 2 * boost
    ids = np.argsort(-scores)[:6]
    v = semantic41.embed([q] + [rows[i]["subject"] for i in ids])
    sims = v[1:] @ v[0]
    dense = search(db, v[0])
    extra = [r for r, s in dense]
    b, e, quotes2 = fact48.signals(q, extra, passages)
    return [(rows[i], scores[i], s, quotes[i]) for i, s in zip(ids, sims, strict=False)], [
        (r, x, s, quote) for (r, s), x, quote in zip(dense, b + 2 * e, quotes2, strict=False)
    ]


def pick(items, weight=20):
    return max(items, key=lambda item: item[1] + weight * item[2])


def respond(path, q, *, learned=False):
    import fact48, library47, rank13

    if not q.strip():
        return "Use /fact65 question" if learned else "Use /fact64 question"
    match = fact48.facts14.movie(q) or fact48.music15.lookup(q)
    if match:
        return f"{match[0]} — {match[1]}"
    if not INDEX.is_file():
        return "Install MiniLM and run python dense64.py with your NQ pack database."
    with packs08.connect(path) as db:
        rows = rank13.candidates(db, q)
        if not rows:
            return "No matching evidence."
        try:
            lex, dense = pool(db, q, rows, library47.lookup(q))
        except (ImportError, FileNotFoundError):
            return "Install the optional MiniLM reader (v0.41)."
        if learned:
            import select65

            items, logits = select65.shortlist(q, lex, dense)
            row, _, _, quote = select65.pick(items, logits, 0.25)
        else:
            row, _, _, quote = pick(lex + dense, 80)
        return fact48.format_answer(db, row, quote)
