"""Resolve immediate subject references before applying the chronological ledger."""

import re
import track24

LINK = re.compile(r"^(?:then|afterwards|after that|following that),? ", re.I)
GROUP = re.compile(rf"({track24.NAME}(?: and {track24.NAME})+) (.+)", re.I)


def expand(body):
    previous = []
    events = []
    for sentence in re.split(r"[.!\n]+", body):
        text = LINK.sub("", " ".join(sentence.split()))
        if not text:
            continue
        group = GROUP.fullmatch(text)
        if group:
            names = re.split(" and ", group[1], flags=re.I)
            action = group[2]
        else:
            name, _, action = text.partition(" ")
            names = [name]
            if name.casefold() in ("he", "she", "they"):
                if not previous or (name.casefold() == "they") != (len(previous) > 1):
                    return None
                names = previous
        if any(n.casefold() in ("he", "she", "they") for n in names):
            return None
        event = track24.EVENT.fullmatch(names[0] + " " + action)
        if not event or (len(names) > 1 and not event[2]):
            return None
        events.extend(n + " " + action for n in names)
        previous = names
    return ". ".join(events)


def solve(body, q):
    if not track24.QUESTION.fullmatch(q.strip()):
        return None
    expanded = expand(body)
    if expanded:
        return track24.solve(expanded, q)


def respond(text):
    body, _, q = text.rpartition("|")
    result = solve(body, q)
    if not result:
        return "Use /track Mira and Jo went to the office. Then they walked to the park. | Where is Jo?"
    answer, route = result
    return answer + " · Location history: " + " → ".join(route)
