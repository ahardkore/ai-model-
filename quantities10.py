"""Narrow compositional arithmetic for explicit expressions, counts and equal groups."""

import re
from fractions import Fraction
from word07 import SMALL


def solve(text):
    s = " ".join(text.lower().strip(" ?.\n").split())
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = re.sub(
        r"\b[a-z]+\b",
        lambda m: (
            str(SMALL[m[0]])
            if m[0] in SMALL
            and isinstance(SMALL[m[0]], int)
            and SMALL[m[0]] <= 20
            and m[0] not in ("double", "twice", "dozen")
            else m[0]
        ),
        s,
    )
    number = r"(\d{1,12}(?:\.\d{1,8})?)"
    m = re.fullmatch(
        r"(?:(?:what is|how much is|calculate|compute) )?"
        + number
        + r"\s*(plus|minus|times|multiplied by|divided by|[+*/×÷-]|% of|percent of)\s*"
        + number,
        s,
    )
    if m:
        a, op, b = m.groups()
        x, y = Fraction(a), Fraction(b)
        if op in ("plus", "+"):
            return x + y, f"{a}+{b}"
        if op in ("minus", "-"):
            return x - y, f"{a}-{b}"
        if op in ("times", "multiplied by", "*", "×"):
            return x * y, f"{a}*{b}"
        if op in ("% of", "percent of"):
            return x * y / 100, f"{a}/100*{b}"
        if not y:
            raise ZeroDivisionError("Division by zero is undefined.")
        return x / y, f"{a}/{b}"
    if re.search(
        r"[$%/]|\d\.\d|-\d|\b(?:twice|double|half|third|dozen|percent|per cent|except|not)\b", s
    ):
        return None
    if re.search(r"\d{13}", s):
        return None
    values = list(map(int, re.findall(r"\d+", s)))
    if len(values) not in (2, 3):
        return None
    # Require a quantity question, not a request for a rate, difference or a subset.
    parts = re.split(r"\bhow many\b", s)
    if len(parts) != 2:
        return None
    story, ask = parts
    if re.search(
        r"\b(?:fewer|more than|less than|difference|short of|cost|price|times as|as many|older|younger)\b",
        s,
    ):
        return None
    a, b = values[:2]
    delta = values[2] if len(values) == 3 else 0
    groups = r"(?:boxes|bags|packs|crates|rows|baskets|cartons|groups|sets|teams|trays|cases|packages|shelves|batches|containers)"
    if re.search(r"\d+ " + groups + r" (?:of|with|containing) \d+ ", story) or re.search(
        r"\d+ " + groups + r"\b[^\d]*\beach\b[^\d]*\d+", story
    ):
        if re.search(groups + r"\b|\beach\b", ask) or re.search(r"\d", ask):
            return None
        if not delta and len(values) == 2:
            return Fraction(a * b), f"{a}*{b}"
        if re.search(
            r"\b(?:use[ds]?|sell[s]?|sold|gave away|give away|lost|remove[ds]?|ate) "
            + str(delta)
            + r"\b",
            story,
        ) and re.search(r"\b(?:left|remain|remaining|now)\b", ask):
            return Fraction(a * b - delta), f"{a}*{b}-{delta}"
        return None
    if (
        re.fullmatch(r"1 \w+ (?:has|holds|contains) \d+ \w+[. ]+", story)
        and len(values) == 3
        and re.search(r"\bin \d+ \w+", ask)
    ):
        return Fraction(b * delta), f"{b}*{delta}"
    if len(values) != 2 or re.search(r"\d", ask):
        return None
    if re.search(r"\b(?:evenly|equally)\b", story) and re.search(r"\b(?:each|per)\b", ask) and b:
        return Fraction(a, b), f"{a}/{b}"
    if re.search(r"\b(?:each|every|per)\b", story) and not re.search(
        r"\b(?:each|per|remaining|left)\b", ask
    ):
        if re.search(r"\d+ \w+ (?:each|per)\b", story) or re.search(
            r"\d+ \w+[. ,]+each \w+ (?:has|holds|contains) \d+", story
        ):
            return Fraction(a * b), f"{a}*{b}"
    if re.search(r"\b(?:each|per|every|equally)\b", s):
        return None
    tail = re.split(r"\d+", story, maxsplit=1)[-1]
    if re.search(
        r"\b(?:sell[s]?|sold|lost|loses|gave|gives|ate|eats|used|uses|leave|leaves|removed|spent|spends|flew away)\b",
        tail,
    ) and re.search(r"\b(?:left|remain|remaining|now|still)\b", ask):
        return Fraction(a - b), f"{a}-{b}"
    if re.search(
        r"\b(?:buys|bought|gets|received|receives|gained|adds|earned|found) \d+\b", tail
    ) and re.search(r"\b(?:now|total|altogether|all)\b", ask):
        return Fraction(a + b), f"{a}+{b}"
    if re.search(
        r"\b(?:has|contains|holds|are|have) \d+ (?:\w+ ){1,3}and \d+ \w+", story
    ) and not re.search(r"\b(?:more|less|another|extra|left|remain)\b", s):
        if re.search(r"\b(?:total|altogether|all|combined)\b", ask) or re.fullmatch(r" \w+", ask):
            return Fraction(a + b), f"{a}+{b}"
    return None
