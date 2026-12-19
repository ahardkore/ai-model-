"""Optional short-answer inference with the local 1.5B model."""

import teacher11
import retrieval09


def short(engine, content):
    return teacher11.complete(
        engine, [dict(role="user", content=content)], 40, ["\n", "<|im_end|>"]
    )


def extract(engine, body, q):
    return short(
        engine,
        "Answer the question by copying the shortest exact answer span from the passage. Return only the answer, no sentence or explanation.\nPassage: "
        + body
        + "\nQuestion: "
        + q
        + "\nAnswer:",
    )


def fact(engine, db, q):
    rows = retrieval09.related(db, q)
    examples = "\n".join(r["subject"] + "? " + r["value"] for r in rows)
    return (
        short(
            engine,
            "Answer the last trivia question with only a short name, number or phrase. The examples may be unrelated.\n"
            + examples
            + "\n"
            + q.rstrip("?")
            + "?",
        ),
        rows,
    )
