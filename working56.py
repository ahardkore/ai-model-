"""Resolve explicit topic returns and exact arithmetic on session-local turns."""

import re
from fractions import Fraction
import geo54, bio55

NUMBER = r"[+-]?(?:\d{1,100}/\d{1,100}|\d{1,100}(?:\.\d{1,100})?|\.\d{1,100})"
REF = r"(?:it|that|that result|the result|my last result|the last result|the previous result)"


def value(answer):
    match = re.fullmatch(
        rf"(?:x = )?({NUMBER})(?:\n(?:Equation:|Calculation:).*?)?",
        answer.strip(),
        re.S,
    )
    if match:
        try:
            return Fraction(match[1])
        except ZeroDivisionError:
            return None


def operation(text):
    text = re.sub(
        r"^(?:then |now |please )+", "", text.casefold().strip().rstrip("?.!")
    )
    for verb, op in [("double", "*"), ("triple", "*"), ("halve", "/")]:
        if re.fullmatch(verb + " " + REF, text):
            return op, Fraction(3 if verb == "triple" else 2)
    for pat, op in [
        (rf"add ({NUMBER}) to {REF}", "+"),
        (rf"subtract ({NUMBER}) from {REF}", "-"),
        (rf"multiply {REF} by ({NUMBER})", "*"),
        (rf"divide {REF} by ({NUMBER})", "/"),
        (rf"increase {REF} by ({NUMBER})%", "increase"),
        (rf"decrease {REF} by ({NUMBER})%", "decrease"),
        (rf"(?:what is )?({NUMBER})% of {REF}", "percent"),
    ]:
        if m := re.fullmatch(pat, text):
            return op, Fraction(m[1])


def route(text, recent):
    if not recent or text.startswith("/"):
        return None
    if m := re.fullmatch(
        r"(?:back to|return to) (?:the )?(?:earlier |previous )?(country|person|calculation)[:,]\s*(.+)",
        text,
        re.I,
    ):
        kind, q = m[1].lower(), m[2]
        for turn in recent:
            if kind == "country" and geo54.previous([turn]):
                return geo54.route(q, [turn])
            if kind == "person" and bio55.previous([turn]):
                return bio55.route(q, [turn])
            if kind == "calculation" and value(turn[1]) is not None:
                text = q
                recent = [turn]
                break
        else:
            return None
    try:
        action = operation(text)
        if not action:
            return None
        op, b = action
        explicit = re.search(r"\b(?:last|previous) result\b", text, re.I)
        a = next(
            (
                v
                for _, answer in (recent if explicit else recent[:1])
                if (v := value(answer)) is not None
            ),
            None,
        )
        if a is None:
            return None
        if op in ("increase", "decrease", "percent"):
            b = {"increase": 1 + b / 100, "decrease": 1 - b / 100, "percent": b / 100}[
                op
            ]
            op = "*"
        import operator

        result = {
            "+": operator.add,
            "-": operator.sub,
            "*": operator.mul,
            "/": operator.truediv,
        }[op](a, b)
        return "Working calculation", f"{result}\nCalculation: ({a}) {op} ({b})"
    except ZeroDivisionError:
        return "Working calculation", "Division by zero is undefined."
