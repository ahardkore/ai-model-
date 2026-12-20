"""Offline typed lookups and exact arithmetic for ordinary chat questions."""

import gzip, json, re
from functools import lru_cache
from fractions import Fraction
from pathlib import Path
import geo32

ROOT = Path(__file__).parent / "releases/v0.85"


@lru_cache(None)
def data(name):
    with gzip.open(ROOT / (name + ".json.gz")) as f:
        return json.load(f)


def authors(q):
    m = re.fullmatch(
        r"(?:who (?:wrote|authored|is the author of|was the author of)|author of) (.+)",
        q,
    ) or re.fullmatch(r"who (?:was|is) (.+) written by", q)
    if not m:
        return
    title = re.sub(r"^the (?:book|novel|play|poem) ", "", m[1])
    k = geo32.key(title)
    entries = data("titles").get(k)
    if not entries:
        return
    labels = [f"{name} [Project Gutenberg #{num}]" for name, num in entries.items()]
    return (
        labels[0]
        if len(labels) == 1
        else "Multiple catalog matches: " + "; ".join(labels[:5])
    )


def geography(q):
    rows, _, _, cities = geo32.atlas()
    m = re.fullmatch(r"(?:what|which) country is (.+) in", q) or re.fullmatch(
        r"(.+) is the capital of (?:which|what) country", q
    )
    if m:
        ids = cities.get(geo32.key(m[1]), set())
        if len(ids) == 1:
            return rows[next(iter(ids))]["name"] + " (capital city, country atlas)"
        return
    field = "area"
    if m := re.fullmatch(
        r"(?:what is (?:the )?(?:total )?area of|how (?:large|big) is) (.+)", q
    ):
        name = m[1]
    elif m := re.fullmatch(
        r"(?:what is (?:the )?population of|how many people live in) (.+)", q
    ):
        field = "population"
        name = m[1]
    elif m := re.fullmatch(
        r"(?:what|which) continent is (.+) (?:located )?(?:in|on)", q
    ):
        field = "continent"
        name = m[1]
    elif m := re.fullmatch(
        r"(?:what|which) (?:is the largest country|country is the largest)(?: in the world)?(?: by area)?",
        q,
    ):
        name = max(
            (r for r in rows.values() if r["alpha3"] != "ATA"),
            key=lambda r: data("areas").get(r["alpha3"], 0),
        )["name"]
    else:
        return
    row = geo32.resolve(name)
    if not row:
        return
    code = row["alpha3"]
    country = row["name"]
    if field == "population":
        if p := data("population").get(code):
            return (
                f"{p[1]:,} people in {country} ({p[0]}, World Bank population series)."
            )
    elif field == "continent":
        region = row["region"]
        if region == "Americas":
            region = (
                "South America"
                if row["subregion"] == "South America"
                else "North America"
            )
        if region:
            return f"{region} — {country} (atlas classification)."
    elif area := data("areas").get(code):
        return f"{country}: {area:,} km² (mledoze country atlas)."


def element(q):
    m = re.fullmatch(
        r"(?:(?:what|which) is (?:the )?)?(?:chemical |element )?(symbol|atomic number|proton count) (?:of|for) (.+)",
        q,
    )
    if m:
        field, key = m.groups()
    elif m := re.fullmatch(
        r"how many protons (?:does (?:an? )?(.+?)(?: atom)? have|are in (?:an? )?(.+?)(?: atom)?)",
        q,
    ):
        field = "atomic number"
        key = m[1] or m[2]
    elif m := re.fullmatch(
        r"(?:what|which) (?:chemical )?element (?:has (?:the )?(?:chemical symbol|symbol|atomic number)|is) (\w+)",
        q,
    ):
        field = "name"
        key = m[1]
    else:
        return
    key = {"aluminium": "aluminum", "sulphur": "sulfur", "caesium": "cesium"}.get(
        key, key
    )
    for name, symbol, n in data("elements"):
        if key in (name, symbol.lower(), str(n)):
            return (
                f"{name.capitalize()} ({symbol}) — atomic number {n}, {n} proton"
                + ("s" if n != 1 else "")
                + "."
            )


def arithmetic(q):
    num = r"([+-]?\d+(?:\.\d+)?)"
    expr = re.sub(r"^(?:what is|calculate|how much is) ", "", q)
    if m := re.fullmatch(num + r" (percent|per cent) of " + num, expr):
        result = Fraction(m[1]) * Fraction(m[3]) / 100
    elif m := re.fullmatch(r"what (?:percent|percentage) of " + num + r" is " + num, q):
        if not Fraction(m[1]):
            return "Undefined: the base is zero."
        return f"{100*Fraction(m[2])/Fraction(m[1])}%"
    elif m := re.fullmatch(
        num + r" (plus|minus|times|multiplied by|divided by|over|[+*/-]) " + num, expr
    ):
        a, b = Fraction(m[1]), Fraction(m[3])
        op = m[2]
        if op in ("plus", "+"):
            result = a + b
        elif op in ("minus", "-"):
            result = a - b
        elif op in ("times", "multiplied by", "*"):
            result = a * b
        elif b:
            result = a / b
        else:
            return "Undefined: division by zero."
    elif m := re.fullmatch(
        r"how many (seconds?|minutes?|hours?|days?|weeks?) (?:are )?in (a|an|one|\d+) (seconds?|minutes?|hours?|days?|weeks?)",
        q,
    ):
        units = dict(second=1, minute=60, hour=3600, day=86400, week=604800)
        result = Fraction(
            (int(m[2]) if m[2].isdigit() else 1) * units[m[3].rstrip("s")],
            units[m[1].rstrip("s")],
        )
    else:
        return
    return str(result)


def definition(q):
    m = re.fullmatch(
        r"(?:define|what is|what are|who is|who was|tell me about|what is the meaning of) (.+)",
        q,
    ) or re.fullmatch(r"what does (.+) mean", q)
    if not m:
        return
    key = re.sub(r"^(?:a|an|the) ", "", m[1])
    words, defs = data("nouns")
    ids = words.get(key)
    if not ids:
        return
    return " · ".join(defs[i] for i in ids) + " [Princeton WordNet 3.0]"


def route(text):
    if text.startswith("/") or len(text) > 500:
        return
    q = (
        " ".join(text.casefold().rstrip("?.! ").split())
        .replace("what’s ", "what is ")
        .replace("what's ", "what is ")
    )
    for label, fn in [
        ("Arithmetic", arithmetic),
        ("Elements", element),
        ("Geography", geography),
        ("Literature", authors),
        ("Dictionary", definition),
    ]:
        if result := fn(q):
            return label, result
