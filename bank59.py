"""Compute nominal ratings from the latest matching user statement, never model text."""

import re
from decimal import Decimal
from memory import history
from workspace import connect

COUNTS = "zero one two three four five six seven eight nine ten eleven twelve".split()
BANK = r"(?:my |the )?((?:[\w-]+ ){0,3}battery bank)"
NUMBER = r"([1-9]\d{0,5}(?:\.\d{1,4})?|0\.\d{1,4})"
DESCRIPTION = re.compile(
    BANK
    + r" (?:has|contains|uses|now has) (\w+) "
    + NUMBER
    + r"[ -]?(?:volts?|v)(?:,? "
    + NUMBER
    + r"[ -]?(?:ah|amp-hours?))? batteries"
    + r"(?: (?:connected|wired))?(?: in (series|parallel))?"
)
QUESTION = re.compile(
    r"(?:what is|what's) (?:the )?(?:total |nominal )?(voltage|capacity|energy) (?:of|for) "
    + BANK
)


def parse(text):
    match = DESCRIPTION.fullmatch(text.casefold().strip().rstrip(".!"))
    if match:
        name, count, volts, capacity, wiring = match.groups()
        if count in COUNTS[1:]:
            count = COUNTS.index(count)
        elif re.fullmatch("[1-9][0-9]{0,4}", count):
            count = int(count)
        else:
            return None
        return (
            name,
            count,
            Decimal(volts),
            Decimal(capacity) if capacity else None,
            wiring,
        )


def rating(data, metric):
    name, count, volts, capacity, wiring = data
    if not wiring:
        return "Are the batteries connected in series or parallel?"
    if metric != "voltage" and capacity is None:
        return "What is the amp-hour rating of each battery?"
    v = volts * (count if wiring == "series" else 1)
    ah = capacity * (count if wiring == "parallel" else 1) if capacity else None
    if metric == "energy":
        calculation = f"{v} V × {ah} Ah = {v * ah} Wh"
    else:
        value, unit, factor = (
            (volts, "V", count if wiring == "series" else 1)
            if metric == "voltage"
            else (capacity, "Ah", count if wiring == "parallel" else 1)
        )
        calculation = f"{factor} × {value} {unit} = {factor * value} {unit}"
    return f"Nominal {metric}: {calculation}. Based on your {name}: {count} batteries in {wiring}."


def route(path, session, text):
    if "battery bank" not in text.casefold():
        return None
    data = parse(text)
    if data:
        answer = f"Noted your {data[0]} configuration in this session."
    else:
        query = QUESTION.fullmatch(text.casefold().strip().rstrip("?"))
        if not query:
            return None
        metric, name = query.groups()
        with connect(path) as db:
            rows = db.execute(
                "SELECT question FROM turns WHERE session=? AND question LIKE '%battery bank%' ORDER BY id DESC",
                (session,),
            )
            data = next(
                (item for (q,) in rows if (item := parse(q)) and item[0] == name), None
            )
            rows.close()
        if not data:
            return None
        answer = rating(data, metric)
    history(path, session, append=(text, answer))
    return "Battery bank", answer
