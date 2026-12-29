"""Relationship and qualifier alignment for question transfer."""

from functools import lru_cache
import re, numpy as np
import fact48 as prior
from choice09 import words

GROUPS = (
    "write writes written wrote author authors authored writer novelist penned",
    "directed director direct directs",
    "play plays played playing portrayed portrays portray actor actress voices voiced",
    "character characters role roles",
    "sing sings singing sang sung singer performed performs",
    "born birth birthplace",
    "die died death passed",
    "founder founded founders established founding",
    "created creator create invented invent inventor developed",
    "released release premiere premiered aired debut debuted",
    "capital",
    "population inhabitants",
    "nationality citizenship",
    "located location situated",
    "married husband wife spouse marry",
    "father dad",
    "mother mom",
    "won win winner winners",
    "president presidency",
    "king queen monarch",
    "named called name",
    "built build constructed",
    "published publication publish",
    "lyrics lyricist",
    "compose composed composer",
    "season seasons",
    "episode episodes",
    "owns owner owned",
    "meaning mean means",
    "currency money",
    "largest biggest",
    "highest tallest",
    "smallest",
    "oldest",
    "youngest",
    "current currently now today",
    "former previous",
    "first earliest inaugural",
    "last latest recent",
    "second",
    "third",
    "before prior",
    "after following",
)
MAP = {w: i for i, g in enumerate(GROUPS) for w in g.split()}


@lru_cache(8192)
def parse(q):
    tokens = words(q)
    head = " ".join(tokens[:3])
    kind = ""
    for k, p in [
        ("time", r"when|(?:what|which) (?:year|date|time|day|month)"),
        ("place", r"where|(?:what|which) (?:city|country|state|place|town)"),
        ("count", r"how (?:many|much|old|long|far|tall)"),
        ("who", r"who|whose|(?:what|which) (?:person|actor|actress|singer|author)"),
        ("why", r"why"),
    ]:
        if re.match("(?:" + p + r")\b", head):
            kind = k
            break
    rel = frozenset(MAP[w] for w in tokens if w in MAP)
    years = frozenset(w for w in tokens if re.fullmatch(r"(?:1\d{3}|20\d\d)", w))
    return kind, rel, years


def alignment(q, related):
    kind, rel, years = parse(q)
    other, tags, dates = parse(related)
    score = (0.45 if kind == other else -1.1) if kind and other else 0
    score += 0.65 * len(rel & tags) - 0.75 * len(rel - tags) - 0.45 * len(tags - rel)
    if years and dates:
        score += 0.5 if years == dates else -2
    return score


def adjust(q, rows):
    return np.array([alignment(q, r["subject"]) for r in rows])


MODEL = prior.rank13.MODEL.with_name("Grove-Relation-v0.49.npz")


def features(q, rows):
    kind, rel, years = parse(q)
    a = words(q)
    out = []
    for row in rows:
        other, tags, dates = parse(row["subject"])
        b = words(row["subject"])
        shared = set(a) & set(b)
        f = [
            bool(kind and kind == other),
            bool(kind and other and kind != other),
            len(rel & tags),
            len(rel - tags),
            len(tags - rel),
            bool(years & dates),
            bool(years - dates),
            bool(dates - years),
            len(set(zip(a, a[1:], strict=False)) & set(zip(b, b[1:], strict=False))) / max(1, len(a) - 1),
            len(shared) / max(len(a), 1),
            len(shared) / max(len(b), 1),
        ]
        for k in range(len(GROUPS)):
            f.extend((k in rel & tags, k in tags - rel, k in rel - tags))
        out.append(f)
    return np.array(out, dtype="f")


@lru_cache(1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return f["w"]


def learned(q, rows):
    return features(q, rows) @ weights()
