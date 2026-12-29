"""Optional secondary evidence from WebQuestions training records."""

from pathlib import Path
from functools import lru_cache
import hashlib, json, subprocess, gzip
import numpy as np
import rank13
from choice09 import words, STOP

DATA = Path(__file__).resolve().parent / "releases/v0.46/questions.json.gz"
URL = "https://api.github.com/repos/brmson/dataset-factoid-webquestions/contents/main/trainmodel.json?ref=668890853388010fe6ae9a5eb035a7917b88933b"


def build():
    raw = subprocess.check_output(
        ["curl", "-fsSL", "-H", "Accept: application/vnd.github.raw+json", URL], timeout=900)
    if (
        hashlib.sha256(raw).hexdigest()
        != "eef8b21e5b65697b643f3904c4f1122f077a8afdf3dc91a2058d3cf7d34baa50"
    ):
        raise ValueError("Source mismatch")
    rows = [
        (r["qId"], r["qText"], r["answers"][0])
        for r in json.loads(raw)
        if len(r["answers"]) == 1 and r["answers"][0]
    ]
    DATA.write_bytes(gzip.compress(json.dumps(rows).encode(), mtime=0))
    print(len(rows))


@lru_cache(1)
def bank():
    from collections import defaultdict

    index = defaultdict(set)
    rows = []
    for ref, q, a in json.loads(gzip.decompress(DATA.read_bytes())):
        tokens = words(q)
        content = set(tokens) - STOP
        for w in content:
            index[w].add(len(rows))
        rows.append(
            (tokens, content, dict(ref=ref, subject=q, value=a, v=a.casefold()))
        )
    return index, rows


def candidates(q):
    tokens = words(q)
    content = set(tokens) - STOP
    index, rows = bank()
    hits = []
    for i in sorted(set().union(*(index.get(w, ()) for w in content))):
        other, terms, row = rows[i]
        overlap = len(content & terms)
        if other != tokens and overlap >= 2 and 3 * overlap >= len(content | terms):
            hits.append((overlap / len(content | terms), row))
    return [r for _, r in sorted(hits, key=lambda t: -t[0])[:10]]


def rank(q, lex, extra):
    if not extra:
        return rank13.rank(q, lex)
    rows = lex + extra
    w = rank13.load()
    x = rank13.features(q, rows)
    x[len(lex) :, 1] = 1 / (np.arange(len(extra)) + 3)
    scores = np.maximum(0, ((x - w["mu"]) / w["std"]) @ w["a"] + w["b"]) @ w["c"]
    return [rows[i] for i in np.argsort(-scores)[:3]]


if __name__ == "__main__":
    build()


def respond(path, q):
    import facts14, music15, packs08

    if not words(q):
        return "Use /fact46 followed by a question."
    match = facts14.movie(q) or music15.lookup(q)
    if match:
        return f"{match[0]} — {match[1]}"
    extra = candidates(q)
    with packs08.connect(path) as db:
        rows = rank(q, rank13.candidates(db, q), extra)
        if not rows:
            return "No matching evidence."
        row = rows[0]
        source = (
            "WebQuestions · " + row["ref"] if row in extra else packs08.cite(db, row)
        )
        return f"Possible answer: {row['value']}\nRelated training question: {row['subject']} · {source}"
