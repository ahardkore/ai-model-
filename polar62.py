"""Answer polar comparisons using the selected local teacher and both sources."""

import re
import bridge50, teacher11


def polar(q):
    return bool(
        re.match(r"^(?:are|were|do|did|have|can|will)\b", q, re.I)
        and re.search(r"\b(?:both|same)\b", q, re.I)
        and not re.search(r"\bor\b", q, re.I)
    )


def decide(engine, q, docs, indices):
    blocks = [f"{docs[i][0]}: {docs[i][1]}" for i in indices]
    value = teacher11.synthesize(engine, q + " Answer yes or no.", blocks)
    return (
        re.split(r"[.,!\s]", value.strip().lower())[0]
        if re.match(r"^(yes|no)(?:[.,!\s]|$)", value.strip(), re.I)
        else None
    )


def respond(engine, q, docs):
    indices = bridge50.select(q, docs)
    answer = decide(engine, q, docs, indices)
    if answer:
        return f"Suggested answer: {answer}\nCompared passages:\n" + "\n\n".join(
            f"{docs[i][0]} — {docs[i][1][:500]}" for i in indices
        )
