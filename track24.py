"""Small deterministic location ledger for explicit chronological narratives."""

import re
from collections import defaultdict

NAME = r"[\w'-]+"
THING = rf"{NAME}(?: {NAME})*?"
EVENT = re.compile(
    rf"({NAME}) (?:(?:moved|went|walked|travelled|traveled|journeyed|returned) (?:back )?to (?:the )?({THING})|(got|grabbed|picked up|took|left|dropped|discarded|put down) (?:the |a |an )?({THING})(?: there)?)",
    re.I,
)
QUESTION = re.compile(
    rf"where (?:is|was|are|were) (?:the )?({THING})(?: before (?:the )?({THING}))?\??", re.I
)


def solve(body, q):
    query = QUESTION.fullmatch(q.strip())
    if not query:
        return None
    paths = defaultdict(list)
    owners = {}

    def move(who, place):
        if not paths[who] or paths[who][-1].casefold() != place.casefold():
            paths[who].append(place)

    for sentence in re.split(r"[.!\n]+", body):
        if not sentence.strip():
            continue
        event = EVENT.fullmatch(" ".join(sentence.split()))
        if not event:
            return None
        person, place, verb, obj = event.groups()
        person = person.casefold()
        if place:
            move(person, place)
            for thing, owner in owners.items():
                if person == owner:
                    move(thing, place)
        else:
            obj = obj.casefold()

            if verb.casefold() in ("left", "dropped", "discarded", "put down"):
                owners.pop(obj, None)
            else:
                owners[obj] = person
            if paths[person]:
                move(obj, paths[person][-1])
            else:
                paths[obj].clear()
    entity, before = query.groups()
    route = paths[entity.casefold()]
    if not route:
        return None
    if before:
        for i in range(len(route) - 1, 0, -1):
            if route[i].casefold() == before.casefold():
                return route[i - 1], route[: i + 1]
        return None
    return route[-1], route


def respond(text):
    body, _, q = text.rpartition("|")
    result = solve(body, q)
    if not result:
        return "Use /track Mira went to the office. Mira took the pen. | Where is the pen? Use explicit names and locations."
    answer, route = result
    return answer + " · Location history: " + " → ".join(route)
