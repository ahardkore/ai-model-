"""Translate conversational measurements to the existing dimensioned solver."""

import re, math
from fractions import Fraction
import science07, reference86

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
NAMES = {
    "celsius": "degC",
    "fahrenheit": "degF",
    "kelvin": "K",
    "fluid ounces": "fluid_ounce",
    "fluid ounce": "fluid_ounce",
    "miles per hour": "mph",
    "kilometers per hour": "km/h",
    "kilometres per hour": "km/h",
    "feet": "ft",
    "inches": "inch",
    "pounds": "lb",
    "ounces": "oz",
    "nautical miles": "nautical_mile",
    "nautical mile": "nautical_mile",
}


def unit(raw):
    raw = re.sub(r"^degrees? ", "", raw.strip(), flags=re.I)
    if raw.lower() in NAMES:
        return NAMES[raw.lower()]
    if m := re.fullmatch(r"(square|cubic) (\w+)", raw, re.I):
        return unit(m[2]) + ("^2" if m[1].lower() == "square" else "^3")
    return raw


def conversion(q):
    if m := re.fullmatch(
        r"how many (.+?) (?:are (?:there )?)?in (a|an|one|" + NUMBER + r") (.+)",
        q,
        re.I,
    ):
        dst, n, src = m.groups()
        n = "1" if n.lower() in ("a", "an", "one") else n
    elif m := re.fullmatch(
        r"(?:(?:what is|what[’\']s|how much is) )?(" + NUMBER + r")\s*(.+?) in (.+)",
        q,
        re.I,
    ):
        n, src, dst = m.groups()
    else:
        return
    src, dst = unit(src), unit(dst)
    if not src or not dst:
        return
    try:
        import pint
    except ImportError:
        return
    try:
        return science07.convert(f"{n} {src} to {dst}")
    except (
        pint.errors.PintError,
        ValueError,
        ArithmeticError,
        TypeError,
        KeyError,
        AssertionError,
    ):
        return


def powers(q):
    expr = re.sub(r"^(?:what is |calculate |find )?(?:the )?", "", q.casefold())
    if m := re.fullmatch(r"square root of (\d{1,18})", expr):
        n = int(m[1])
        root = math.isqrt(n)
        return str(root) if root * root == n else f"√{n} ≈ {math.sqrt(n):.12g}"
    if m := re.fullmatch(
        r"(-?\d{1,12}) (?:to the power of |raised to )([+-]?\d{1,2})", expr
    ):
        base, exp = map(int, m.groups())
        if base == 0 and exp <= 0:
            return "Undefined."
        return str(Fraction(base) ** exp)


def route(text):
    if text.startswith("/") or len(text) > 500:
        return
    q = " ".join(text.rstrip("?.! ").split())
    if answer := powers(q):
        return "Arithmetic", answer
    if answer := conversion(q):
        return "Unit conversion", answer
    if m := re.fullmatch(
        r"(?:what (?:is|are)|define|tell me about) (?:the |a |an )?(.+)", q.casefold()
    ):
        if m[1] in science07.BIO:
            return "Science", science07.BIO[m[1]]
    return reference86.route(text)
