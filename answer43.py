"""Fuse retrieval margins with reader scores; keep answer expansions extractive."""

import re, numpy as np
import rank42, evidence33


def refine(q, value, quote):
    value = re.sub(r"^\d+-\d+\.\s+(?=[A-Z]{2,}\s+\d)", "", value)
    if quote.count(value) != 1:
        return value
    before, _, after = quote.partition(value)
    modifier = re.search(
        r"\b(?:about|approximately|nearly|roughly|over|under|at least|at most|more than|less than)\s+$",
        before,
        re.I,
    )
    if modifier and re.match(
        r"(?:\d|[a-z]+-(?:half|thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?))",
        value,
        re.I,
    ):
        return modifier[0] + value
    head = re.match(r"(?:what|which)\s+([a-z]+)\b", q, re.I)
    if head:
        noun = re.escape(head[1])
        title = re.search(r"\b" + noun + r"\s+$", before, re.I)
        if (
            title
            and title[0][0].isupper()
            and re.fullmatch(r"[A-Z][\w.-]+(?: [A-Z][\w.-]+)+", value)
        ):
            return title[0] + value
        suffix = re.match(r"\s+" + noun + r"\b", after, re.I)
        if suffix and value.isalpha():
            return value + suffix[0]
    return value


def compare(net, q, rows):
    if not rows:
        return None, None
    scores = rank42.features(q, rows) @ rank42.load()
    order = np.argsort(-scores, kind="stable")[:4]
    candidates = evidence33.evaluate(net, q, [rows[i] for i in order])
    old = evidence33.best(candidates)
    fused = [
        (s + scores[order[i]], refine(q, v, quote), quote, source, i)
        for s, v, quote, source, i in candidates
    ]
    return old, evidence33.best(fused)


def respond(q):
    rows = evidence33.manual(q, limit=12)
    if not rows:
        return "No matching passages."
    try:
        net = evidence33.mobile20.load()
    except (ImportError, FileNotFoundError):
        return "Install the optional MobileBERT reader per releases/v0.20/README.md."
    _, hit = compare(net, q, rows)
    if not hit:
        return "No answer found."
    _, answer, quote, source, _ = hit
    return f"Suggested answer: {answer}\n{source}\n“{quote}”"
