"""FTS shortlist, token alignment reranking and local extractive reading."""

import sqlite3
from pathlib import Path
from contextlib import closing
from choice09 import words, STOP, encode
import extract10

INDEX = Path(__file__).resolve().parent / "wiki16.db"
IGNORE = STOP | set(
    "who where when did why there many much most about its their".split()
)


def terms(q):
    return list(dict.fromkeys(w for w in words(q) if w not in IGNORE))[:12]


def search(q, path=INDEX):
    tokens = terms(q)
    if not tokens or not path.is_file():
        return []
    query = " OR ".join('"' + t + '"' for t in tokens)
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "select title,body,source from passages where passages match ? order by bm25(passages,3,1,0) limit 12",
            (query,),
        ).fetchall()
    a, A = encode(tokens)
    out = []
    for i, (title, body, source) in enumerate(rows):
        content = [w for w in words(title + " " + body) if w not in IGNORE][:180]
        if not content:
            continue
        b, B = encode(content)
        alignment = (A @ B.T).max(1)
        coverage = len(set(tokens) & set(content)) / len(tokens)
        score = 0.4 * coverage + 0.3 * alignment.mean() + 0.2 * (a @ b) + 0.1 / (i + 1)
        out.append((float(score), coverage, title, body, source))
    return sorted(out, reverse=True)


def read(q, path=INDEX, retrieve=search):
    rows = retrieve(q, path)
    if not rows:
        return None
    score, coverage, title, body, source = rows[0]
    answer, quote = extract10.select(body, q)
    return answer, f"{source} · {title} — “{quote}”", coverage, score


def prefer(q, hit, related):
    tokens = set(terms(q))
    if not hit or hit[2] < 1 or len(tokens) < 2 or hit[3] < 0.80:
        return False
    if related and len(tokens & set(terms(related[0]["subject"]))) >= 0.7 * len(tokens):
        return False
    return not set(words(hit[0])).issubset(set(words(q)))


def generate(engine, q, retrieve=search):
    import teacher11

    rows = retrieve(q)[:2]
    if not rows:
        return ""
    return teacher11.synthesize(
        engine, q, [title + ": " + body for _, _, title, body, _ in rows]
    )


def respond(q, engine=None, retrieve=search):
    if not INDEX.is_file():
        return "Run python build16.py to install the Wikipedia passage index."
    tokens = words(q)
    if (
        tokens[:2] in (["what", "is"], ["who", "is"], ["who", "was"])
        and 2 < len(tokens) <= 14
    ):
        phrase = 'title : "' + " ".join(tokens[2:]) + '"'
        with closing(sqlite3.connect(INDEX)) as db:
            for title, body, source in db.execute(
                "select title,body,source from passages where passages match ? order by rowid limit 100",
                (phrase,),
            ):
                if words(title) == tokens[2:]:
                    return f"{source} · {title}\n{body}"
    rows = retrieve(q)[:2]
    if not rows:
        return "No matching passages."
    if engine is not None:
        answer = generate(engine, q, retrieve)
    else:
        answer = extract10.select(rows[0][3], q)[0]
    sources = [f"{source} · {title}\n{body}" for _, _, title, body, source in rows]
    return (
        "Suggested answer: " + (answer or "No answer") + "\n\n" + "\n\n".join(sources)
    )
