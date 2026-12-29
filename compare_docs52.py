"""Two-source chronological and quantity comparisons, with explicit operands."""

import re
from decimal import Decimal
import bridge50, bridge51, bio30


def comparison_dates(summary):
    # Some WikiBio passages lost the dash between two complete calendar dates.
    full = rf"{bio30.MONTH} \d{{1,2}},? \d{{4}}"
    summary = re.sub(rf"({full})(?={full})", r"\1 -- ", summary[:320], flags=re.I)
    return bio30.dates(summary)


def extract(body, field):
    text = body.casefold().replace("–", "--").replace("—", "--")
    if field in ("birth", "death"):
        dates = comparison_dates(text)
        date = dates.get(field + "_date")
        if date:
            return int(date[-4:])
        cue = "born" if field == "birth" else "died"
        match = re.search(
            r"\b"
            + cue
            + r"\b[^.();\d]{0,25}(?:\d{1,2}\s+)?(?:[a-z]+\s+)?(?:\d{1,2},?\s+)?(\d{4})\b",
            text[:320],
        )
        if match:
            return int(match[1])
    elif field == "formation":
        match = re.search(
            r"\b(?:formed|founded|established)\b[^.;\d]{0,55}\b(\d{4})\b", text
        )
        if match:
            return int(match[1])
    else:
        number = r"(\d[\d,]*(?:\.\d+)?)\s*(million|thousand|billion)?"
        match = re.search(
            (
                r"\bpopulation (?:of |is |was |: )?(?:about |approximately )?" + number
                if field == "population"
                else number + r"\s+(?:known )?species\b"
            ),
            text,
        )
        if match:
            return (
                Decimal(match[1].replace(",", ""))
                * {
                    None: 1,
                    "thousand": 1000,
                    "million": 1000000,
                    "billion": 1000000000,
                }[match[2]]
            )


def compare(q, docs, indices):
    q = q.casefold()
    if not re.search(r"\b(?:which|who)\b", q):
        return None
    if "population" in q:
        field = "population"
    elif "species" in q:
        field = "species"
    elif re.search(r"\b(?:born|older|younger)\b", q):
        field = "birth"
    elif re.search(r"\b(?:died|die)\b", q):
        field = "death"
    elif re.search(r"\b(?:formed|founded|established)\b", q):
        field = "formation"
    else:
        return None
    lower = bool(re.search(r"\b(?:first|earlier|older|lower|fewer|smaller)\b", q))
    higher = bool(
        re.search(r"\b(?:later|last|younger|higher|more|larger|greater)\b", q)
    )
    if lower == higher:
        return None
    pair = [docs[i] for i in indices]
    values = [extract(b, field) for _, b in pair]
    if None in values or values[0] == values[1]:
        return None
    winner = int((values[0] < values[1]) == higher)
    return pair[winner][0], field, values


def respond(text):
    parsed = bridge50.parse(text)
    if not parsed:
        return "Use /bridge52 question | title :: passage | title :: passage"
    q, docs = parsed
    indices = bridge50.select(q, docs)
    result = compare(q, docs, indices)
    if not result:
        return bridge51.respond(text)
    answer, field, values = result
    return f"Suggested answer: {answer}\nCompared {field}: " + " · ".join(
        f"{docs[i][0]} = {v}" for i, v in zip(indices, values, strict=False)
    )
