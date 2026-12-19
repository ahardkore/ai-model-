"""Resolve total-vs-rate and whole-container questions in short arithmetic stories."""

import re, math
from fractions import Fraction
import roles71, math68


def infer(text):
    t, n = math68.parse(text)
    if not 2 <= len(n) <= 5:
        return None
    story, sep, ask = " ".join(t).rpartition("how many ")
    if not sep or "%" in t:
        return None
    if len(n) == 2:
        a, b = n
        if "rows" in story and "columns" in story and "in all" in ask:
            return a * b, f"{a} * {b}"
        if (
            re.search(r"\b(?:start with|originally|at first|in the beginning)\b", ask)
            and "now" in story
        ):
            if re.search(r"\b(?:gave|gives|sent) (?:her|him|them|me)\b", story):
                return b - a, f"{b} - {a}"
        if (
            re.search(
                r"\b(each|every|per|equally|evenly|split|shared|divided|fit|holds|can carry|at a time)\b",
                story,
            )
            and min(n) > 1
        ):
            big, small = max(n), min(n)
            question_unit = ask.split()[0] if ask.split() else ""
            after_rate = re.findall(r"\b(?:each|every|per) (\w+)", story)
            groups = any(question_unit.rstrip("s") == w.rstrip("s") for w in after_rate)
            capacity = bool(
                re.search(r"\b(?:needed|required|at least|must|minimum)\b", ask)
            )
            if groups or capacity or re.search(r"\b(?:each|per|apiece|every)\b", ask):
                expr = f"{big} / {small}"
                if capacity and all(v.denominator == 1 for v in n):
                    return Fraction(math.ceil(big / small)), f"ceil({expr})"
                if big % small == 0:
                    return big / small, expr
    return None


def predict(text):
    result = infer(text) or roles71.predict(text)
    if not result:
        return None
    v, e = result
    if v.denominator > 1 and "/" in e and "how many" in text.lower():
        q = text.lower().rsplit("how many", 1)[1]
        if re.search(r"\b(?:needed|required|need|at least|must|minimum)\b", q):
            return Fraction(math.ceil(v)), f"ceil({e})"
        if re.search(r"\b(?:full|complete|whole|can|could|maximum)\b", q):
            return Fraction(math.floor(v)), f"floor({e})"
    return result
