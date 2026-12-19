"""Explicit category inference and transitive ordering for controlled English."""

import re
from collections import defaultdict, deque


def singular(noun):
    irregular = {
        "mice": "mouse",
        "wolves": "wolf",
        "geese": "goose",
        "children": "child",
        "people": "person",
    }
    return irregular.get(
        noun, noun.removesuffix("s") if not noun.endswith(("ss", "us")) else noun
    )


def path(graph, start, end):
    queue = deque([(start, [start])])
    visited = {start}
    while queue:
        node, chain = queue.popleft()
        for child in sorted(graph[node]):
            if child == end:
                return chain + [child]
            if child not in visited:
                visited.add(child)
                queue.append((child, chain + [child]))
    return None


def solve(body, question):
    kinds = {}
    colors = {}
    rules = {}
    graph = defaultdict(set)
    for sentence in re.split(r"[.\n!]+", body.casefold()):
        s = " ".join(sentence.split())
        if not s:
            continue
        if m := re.fullmatch(
            r"(?:the )?(.+?) is (?:bigger|larger) than (?:the )?(.+)", s
        ):
            graph[m[1]].add(m[2])
        elif m := re.fullmatch(
            r"(?:the )?(.+?) (?:fits (?:inside|in)|is smaller than) (?:the )?(.+)", s
        ):
            graph[m[2]].add(m[1])
        elif m := re.fullmatch(r"(?:all )?(\w+) are afraid of (\w+)", s):
            key, value = singular(m[1]), singular(m[2])
            if rules.setdefault(key, value) != value:
                return None
        elif m := re.fullmatch(r"(\w+) is an? (\w+)", s):
            if kinds.setdefault(m[1], m[2]) != m[2]:
                return None
        elif m := re.fullmatch(r"(\w+) is (\w+)", s):
            if colors.setdefault(m[1], m[2]) != m[2]:
                return None
        else:
            return None
    q = " ".join(question.casefold().strip().rstrip("?").split())
    if m := re.fullmatch(r"what is (\w+) afraid of", q):
        kind = kinds.get(m[1])
        value = rules.get(kind)
        if value:
            return (
                value,
                f"Deduction: {m[1]} belongs to the {kind} category; its stated fear is {value}.",
            )
        return None
    if m := re.fullmatch(r"what colou?r is (\w+)", q):
        name = m[1]
        if name in colors:
            return colors[name], "Explicit statement."
        kind = kinds.get(name)
        peers = {k: v for k, v in colors.items() if kind and kinds.get(k) == kind}
        if len(set(peers.values())) == 1:
            return (
                next(iter(peers.values())),
                f'Inductive guess from {", ".join(peers)} in the {kind} category, not a certainty.',
            )
        return None
    if m := re.fullmatch(r"is (?:the )?(.+?) (?:bigger|larger) than (?:the )?(.+)", q):
        a, b = m.groups()
    elif m := re.fullmatch(
        r"(?:does (?:the )?(.+?) fit (?:in|inside)|is (?:the )?(.+?) smaller than) (?:the )?(.+)",
        q,
    ):
        a, b = m[3], m[1] or m[2]
    else:
        return None
    forward = path(graph, a, b)
    reverse = path(graph, b, a)
    if bool(forward) == bool(reverse):
        return None
    return ("yes" if forward else "no"), "Size order: " + " > ".join(forward or reverse)


def respond(text):
    body, _, q = text.rpartition("|")
    result = solve(body, q)
    if not result:
        return "No unambiguous inference. Use /logic A is larger than B. B is larger than C. | Is A larger than C?"
    return " · ".join(result)
