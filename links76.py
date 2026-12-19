"""Pair sources through distinct question mentions and title references in the text."""

from html import unescape
from itertools import combinations
import re
import bridge50


def tokens(text):
    return re.findall(r"\w+", unescape(text).casefold())


def title(text):
    return tokens(re.sub(r"\s*\([^()]*\)$", "", text))


def pick(q, docs, prior=None):
    query = tokens(q)
    titles = [title(t) for t, b in docs]
    bodies = [tokens(b) for t, b in docs]
    old = bridge50.select(q, docs)
    base = set(old)

    def mentions(t):
        return {
            k
            for i in range(len(query))
            if query[i : i + len(t)] == t
            for k in range(i, i + len(t))
        }

    hits = [mentions(t) for t in titles]

    def link(i, j):
        t = titles[j]
        if not t or t == titles[i] or bridge50.contains(t, titles[i]):
            return 0
        if bridge50.contains(t, bodies[i]):
            return 1
        short = title(docs[j][0].partition(",")[0])
        if short != t and bridge50.contains(short, bodies[i]):
            return 0.8
        return 0

    def score(pair):
        i, j = pair
        a, b = hits[i], hits[j]
        disjoint = bool(a and b and not a & b)
        cross = prior.get(frozenset(pair), 0) if prior else 0
        return (
            9 * disjoint
            + 2 * bool(a | b)
            + 1.5 * len(a | b)
            + 7 * max(link(i, j), link(j, i))
            + 2 * len(base.intersection(pair))
            + cross
        )

    pair = max(combinations(range(len(docs)), 2), key=score)
    return tuple(sorted(pair, key=lambda i: (len(hits[i]), i == old[0]), reverse=True))
