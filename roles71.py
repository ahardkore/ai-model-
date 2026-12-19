"""Resolve target units, price totals and simple inventory changes before transfer."""

import re
import school70, math68


def infer(text):
    tokens, n = math68.parse(text)
    if not 2 <= len(n) <= 5 or "%" in tokens:
        return None
    t = " ".join(tokens)
    parts = re.split(r"\bhow (?:many|much) ", t)
    if len(parts) != 2:
        return None
    body, ask = parts
    pos = [i for i, w in enumerate(tokens) if w == "#"]

    def calc(code):
        return math68.execute(code, n)

    if len(n) == 2:
        if re.match(r"(?:more|fewer|less) ", ask) and "than" in ask:
            return calc("- number0 number1" if n[0] >= n[1] else "- number1 number0")
        rel = re.search(
            r"(\w+) (?:has|had|owns) # (more|less|fewer) \w+ than (\w+)", body
        )
        if rel and rel[1] in ask.split() and rel[3] not in ask.split():
            return calc(("+ " if rel[2] == "more" else "- ") + "number1 number0")
        if (
            re.search(r"\b(?:originally|at first|start with|in the beginning)\b", ask)
            and "now" in body
        ):
            if re.search(r"\b(?:gave|lost|took|spent|sold|ate)\b", body):
                return calc("+ number0 number1")
            if re.search(r"\b(?:found|received|bought|got)\b", body):
                return calc("- number1 number0")
    if len(n) < 3 or "#" in ask:
        return None
    prices = [i for i, p in enumerate(pos) if p and tokens[p - 1] == "$"]
    if len(n) == 3 and len(prices) == 2 and "each" in body and "spend" in ask:
        i = next(k for k in range(3) if k not in prices)
        for j in prices:
            if tokens[pos[j] + 1 : pos[j] + 2] == ["each"]:
                k = next(x for x in prices if x != j)
                return calc(f"+ * number{i} number{j} number{k}")
    if re.search(r"\b(?:per|each|every|times|twice|half|double|equally|evenly)\b", t):
        return None
    target = re.match(r"(?:(?:more|additional) )?(\w+)", ask)
    if not target:
        return None
    unit = target[1]
    ids = []
    for i, p in enumerate(pos):
        tail = tokens[p + 1 : p + 3]
        if unit in tail:
            ids.append(i)
    if len(ids) < 2:
        return None
    if re.search(r"\b(?:left|remain|remaining|need|more|rest)\b", ask):
        k = max(ids, key=lambda i: n[i])
        others = [i for i in ids if i != k]
        if n[k] >= sum(n[i] for i in others):
            return calc(
                "- number"
                + str(k)
                + " "
                + "+ " * (len(others) - 1)
                + " ".join(f"number{i}" for i in others)
            )
    if re.search(r"\b(?:in all|total|altogether|combined|together)\b", ask):
        return calc("+ " * (len(ids) - 1) + " ".join(f"number{i}" for i in ids))


def predict(text):
    return infer(text) or school70.predict(text)
