"""Rank possible relation paths against a question, using only the selected session."""

import re
from collections import defaultdict
from functools import lru_cache
import numpy as np
import graph99, semantic41, book_graph, packs08


def identify(g, q):
    words = re.sub(r"['’]s\b", "", q.strip().rstrip("?!."), flags=re.I).split()
    matches = []
    for i in range(len(words)):
        for end in range(min(i + 10, len(words)), i, -1):
            key = packs08.norm(" ".join(words[i:end]).strip(".,;:"))
            if key in g.aliases and len(key) > 1:
                matches.append((i, end, key))
                break
    longest = [
        m
        for m in matches
        if not any(
            a <= m[0] and b >= m[1] and b - a > m[1] - m[0] for a, b, _ in matches
        )
    ]
    if len(longest) != 1:
        return
    i, j, entity = longest[0]
    return entity, " ".join(words[:i] + ["entity"] + words[j:]).casefold()


def paths(g, entity):
    # Enumerate only attested simple paths; combine parallel sources at execution.
    outgoing = defaultdict(list)
    for (node, rel), targets in g.links.items():
        outgoing[node].append((rel, targets))
    todo = [(n, (), {n}) for n in g.aliases[entity]]
    options = set()
    expanded = 0
    while todo:
        node, chain, seen = todo.pop()
        expanded += 1
        if expanded > 512:
            return []
        for rel, targets in outgoing[node]:
            if chain and chain[-1].lstrip("^") == rel.lstrip("^"):
                continue
            next_path = chain + (rel,)
            for target in targets:
                if target in seen:
                    continue
                options.add(next_path)
                if len(options) > 48:
                    return []
                if len(next_path) < 3:
                    todo.append((target, next_path, seen | {target}))
    return sorted(options)


VERBS = {v: k for k, v in reversed(list(book_graph.VERBS.items()))}


def prompts(path):
    noun = "entity"
    if any(r in ("location", "resource") or r.endswith(" year") for r in path[:-1]):
        return []
    for rel in path:
        if rel.startswith("^"):
            verb = VERBS.get(rel[1:])
            if not verb:
                return []
            noun = f"the thing {noun} {verb}"
        elif rel.endswith(" year"):
            noun = f"the year {noun} was {VERBS.get(rel[:-5],rel[:-5])}"
        elif rel == "location":
            return ["where is " + noun + " located", "the location of " + noun]
        elif rel == "resource":
            return [
                "what does " + noun + " require",
                "what resource is used by " + noun,
            ]
        else:
            noun = f"the {rel} of {noun}"
    if path[-1].startswith("^"):
        return [noun, "what is " + noun]
    if path[-1].endswith(" year"):
        return [noun, noun.replace("the year", "when was", 1).replace(" was ", " ", 1)]
    texts = [noun, "who is " + noun]
    if len(path) == 1 and path[0] in VERBS:
        texts.append("who " + VERBS[path[0]] + " entity")
    return texts


@lru_cache(64)
def prototypes(options):
    labels = []
    texts = []
    for path in options:
        for phrase in prompts(path):
            labels.append(path)
            texts.append(phrase)
    if not texts:
        return [], None
    return labels, np.vstack(
        [semantic41.embed(texts[i : i + 12]) for i in range(0, len(texts), 12)]
    )


def answer(db, session, q):
    if not 4 <= len(q) <= 240:
        return
    g = graph99.library(db, session)
    if not g:
        return
    match = identify(g, q)
    if not match:
        return
    entity, masked = match
    options = paths(g, entity)
    # A request for a location must end at a location, not at the
    # organization mentioned as an intermediate subject.
    if re.match(
        r"^(where\b|(?:in )?(?:what|which) (?:city|country|place|town|location)\b)",
        masked,
    ):
        options = [path for path in options if path[-1] == "location"]
    elif re.match(r"^(when|(?:in )?(?:which|what) year)\b", masked):
        options = [path for path in options if path[-1].endswith(" year")]
    elif masked.startswith("who "):
        options = [path for path in options if path[-1] in VERBS]
    try:
        labels, mat = prototypes(tuple(options))
        if not labels:
            return
        sims = mat @ semantic41.embed([masked])[0]
    except (ImportError, FileNotFoundError):
        return "Install MiniLM per releases/v0.41/README.md or use /graph books."
    scores = {}
    for path, s in zip(labels, sims, strict=False):
        score = float(s) - 0.035 * (len(path) - 1)
        scores[path] = max(score, scores.get(path, -1))
    best = max(scores, key=scores.get)
    if scores[best] < 0.48:
        return
    result = g.follow(entity, best)
    if result:
        return result + "\nSuggested book path: " + " → ".join(best)
