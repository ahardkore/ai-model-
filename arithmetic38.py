"""Retrieve numeric demonstrations from the training split only."""

import re, json, sqlite3, gzip
from pathlib import Path
from functools import lru_cache
import teacher11, arithmetic37
from choice09 import words, STOP

BANK = Path(__file__).resolve().parent / "releases/v0.38/examples.json.gz"


def terms(q):
    return [
        w
        for w in words(q.replace("%", " percent ").replace("$", " dollars "))
        if w not in STOP and not w.isnumeric()
    ]


@lru_cache(1)
def index():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute(
        "create virtual table examples using fts5(body,question unindexed,program unindexed,tokenize='porter unicode61')"
    )
    db.executemany(
        "insert into examples values(?,?,?)",
        [
            (" ".join(terms(q)), q, code)
            for q, code in json.loads(gzip.decompress(BANK.read_bytes()))
        ],
    )
    db.commit()
    return db


def select(q):
    keys = list(dict.fromkeys(terms(q)))[:48]
    if not keys:
        return []
    match = " OR ".join('"' + k + '"' for k in keys)
    rows = index().execute(
        "select question,program from examples where examples match ? order by rank limit 40",
        (match,),
    )

    def count(text):
        return len(
            re.findall(
                r"\d+(?:[.,]\d+)*|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|half|twice|double|dozen)\b",
                text.lower(),
            )
        )

    n = count(q)
    pool = [(text, code) for text, code in rows if words(text) != words(q)]
    return sorted(pool, key=lambda row: abs(count(row[0]) - n))[:3]


def predict(engine, q, retrieve=select):
    examples = retrieve(q)
    while True:
        messages = [
            dict(
                role="system",
                content="Solve using Python arithmetic assignments only. Use prior step variables. End with answer = expression. No explanations.",
            )
        ]
        for text, code in examples:
            messages.extend(
                [dict(role="user", content=text), dict(role="assistant", content=code)]
            )
        messages.append(dict(role="user", content=q))
        if (
            len(
                engine.tokenize(
                    teacher11.prompt(messages).encode(), add_bos=False, special=True
                )
            )
            + 144
            <= engine.n_ctx()
        ):
            break
        if not examples:
            raise ValueError("Shorten the problem")
        examples.pop()
    code = (
        teacher11.complete(engine, messages, 144)
        .strip()
        .removeprefix("```python")
        .removeprefix("```")
        .removesuffix("```")
        .strip()
    )
    try:
        return arithmetic37.calculate(code), code
    except (ValueError, ArithmeticError, SyntaxError, RecursionError):
        return None


def respond(engine, q, retrieve=select):
    result = predict(engine, q, retrieve)
    if not result:
        return "Could not interpret generated arithmetic. Try /word."
    return f"Estimated answer: {result[0]}\nInferred steps (check the interpretation):\n{result[1]}"
