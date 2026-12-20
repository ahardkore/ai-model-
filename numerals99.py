"""Ordinary chat conversion between common written integer representations."""

import re

VALUES = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)
BASES = {
    "hex": 16,
    "hexadecimal": 16,
    "decimal": 10,
    "binary": 2,
    "octal": 8,
    "base 2": 2,
    "base 8": 8,
    "base 10": 10,
    "base 16": 16,
}
KINDS = r"(?:roman numerals?|" + "|".join(BASES) + r")"


def roman(n):
    if not 1 <= n <= 3999:
        raise ValueError
    result = ""
    for value, symbol in VALUES:
        count, n = divmod(n, value)
        result += symbol * count
    return result


def number(text):
    result = 0
    rest = text.upper()
    for value, symbol in VALUES:
        while rest.startswith(symbol):
            result += value
            rest = rest[len(symbol) :]
    if roman(result) != text.upper():
        raise ValueError
    return result


def answer(text):
    q = " ".join(text.casefold().split()).rstrip("?.")
    if len(q) > 180:
        return
    m = re.fullmatch(
        r"(?:what (?:number|value) does|what does) (?:the )?roman numeral ([ivxlcdm]+) (?:represent|mean|stand for)",
        q,
    )
    if m:
        q = "convert roman numeral " + m[1] + " to decimal"
    m = re.fullmatch(
        rf"(?:what is|convert|write|express) (?:the )?(?:({KINDS}) )?([a-z0-9+-]+)(?: from ({KINDS}))? (?:in|to|as) ({KINDS})",
        q,
    )
    if not m or (m[1] and m[3]):
        return
    source = m[1] or m[3] or "decimal"
    target = m[4]
    token = m[2]
    if (
        not m[1]
        and not m[3]
        and target == "decimal"
        and re.fullmatch("[ivxlcdm]+", token)
    ):
        source = "roman numeral"
    try:
        n = number(token) if source.startswith("roman") else int(token, BASES[source])
        if target.startswith("roman"):
            return roman(n)
        return format(n, {2: "b", 8: "o", 10: "d", 16: "X"}[BASES[target]])
    except ValueError:
        return
