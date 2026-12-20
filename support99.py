"""Literal support experiment; overlap alone cannot verify a factual claim."""

import re


def supported(answer, title, quote):
    tokens = re.findall(r"\w+", answer.casefold())
    if not tokens:
        return False
    phrase = " " + " ".join(tokens) + " "
    return any(
        phrase in " " + " ".join(re.findall(r"\w+", text.casefold())) + " "
        for text in (title, quote)
    )
