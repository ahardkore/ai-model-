"""Joint selection of complementary documents from a local shortlist."""

from collections import Counter
from itertools import combinations
from math import log
import re
from choice09 import words, STOP

IGNORE = STOP | set(
    "who which what where when how why did does also from by born both there has had their its his her".split()
)


def content(text):
    return [x for x in words(text) if x not in IGNORE]


def contains(phrase, tokens):
    return bool(phrase) and " " + " ".join(phrase) + " " in " " + " ".join(tokens) + " "


def select(q, docs, joint=True):
    if len(docs) < 2:
        raise ValueError("Provide at least two documents")
    titles = [content(re.sub(r"\s*\([^()]*\)$", "", t)) for t, _ in docs]
    bodies = [content(b) for _, b in docs]
    query = content(q)
    terms = set(query)
    sets = [set(t + b) for t, b in zip(titles, bodies, strict=False)]
    freq = Counter(x for s in sets for x in s)

    def weight(x):
        return log((len(docs) + 1) / (freq[x] + 1)) + 0.25

    def mass(s):
        return sum(weight(x) for x in sorted(s))

    hits = [s & terms for s in sets]
    scores = [
        mass(h) + mass(terms & set(t)) + 3 * contains(t, query)
        for h, t in zip(hits, titles, strict=False)
    ]
    if not joint:
        return tuple(sorted(range(len(docs)), key=scores.__getitem__, reverse=True)[:2])

    def link(i, j):
        t = titles[j]
        if not t or t == titles[i] or not contains(t, bodies[i]):
            return 0
        return min(5, 1 + mass(set(t)))

    def pair(indices):
        i, j = indices
        return (
            scores[i]
            + scores[j]
            + mass(hits[i] | hits[j])
            + max(link(i, j), link(j, i))
        )

    a, b = max(combinations(range(len(docs)), 2), key=pair)
    return (a, b) if scores[a] >= scores[b] else (b, a)


def read(net, q, docs, indices):
    return net.select("\n\n".join(docs[i][1] for i in indices), q)[0]


def parse(text):

    q, *parts = map(str.strip, text.split("|"))
    docs = []
    for part in parts:
        title, _, body = part.partition("::")
        docs.append((title.strip(), body.strip()))
    if not q or not 2 <= len(docs) <= 16 or not all(t and b for t, b in docs):
        return None
    return q, docs


def respond(text, engine=None):
    import teacher11

    parsed = parse(text)
    if parsed is None:
        return "Use /bridge question | title :: passage | title :: passage (2–16 documents)"
    q, docs = parsed
    indices = select(q, docs)
    selected = [docs[i] for i in indices]
    citations = "\n\n".join(t + " — " + b[:500] for t, b in selected)
    if engine is None:
        try:
            import mobile20

            net = mobile20.load()
        except (ImportError, FileNotFoundError):
            return "Selected passages:\n" + citations
        answer = read(net, q, docs, indices)
    else:
        answer = teacher11.synthesize(engine, q, [b for _, b in selected])
    return f"Suggested answer: {answer}\nSelected passages:\n{citations}"
