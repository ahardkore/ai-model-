"""Classify a masked question, then plan a typed path from an identified entity."""

from pathlib import Path
from functools import lru_cache
import re, zlib
import numpy as np
import geo32, graph99, semantic41

MODEL = Path(__file__).parent / "models/Grove-Planner-v0.99.npz"
# The semantic model predicts a goal, not a particular route or answer. Bridges
# determine which graph relations can take the entity to a suitable starting type.
GOALS = {
    "country": {
        "airport": ["airport country"],
        "laureate": ["birth country"],
        "capital": ["^capital"],
    },
    **{
        r: {"country": [r]}
        for r in (
            "currency",
            "currency code",
            "region",
            "capital",
            "neighbor",
            "language",
        )
    },
    **{
        r: {"company": [r]}
        for r in ("headquarters", "sector", "industry", "ticker", "founded")
    },
    "exchange": {"ticker": ["exchange"]},
    "company": {"ticker": ["^ticker"]},
    "winner": {"award": ["winner"]},
    "award": {"laureate": ["^winner"]},
}
BRIDGES = {
    "award": ("winner", "laureate"),
    "laureate": ("birth country", "country"),
    "airport": ("airport country", "country"),
    "capital": ("^capital", "country"),
    "company": ("ticker", "ticker"),
    "ticker": ("^ticker", "company"),
}


def plan(kind, goal):
    path = []
    seen = set()
    while kind not in seen:
        seen.add(kind)
        if kind in GOALS.get(goal, {}):
            result = path + GOALS[goal][kind]
            if any(
                a.lstrip("^") == b.lstrip("^") and a != b
                for a, b in zip(result, result[1:], strict=False)
            ):
                return
            return result
        if kind not in BRIDGES:
            return
        rel, kind = BRIDGES[kind]
        path.append(rel)


@lru_cache(1)
def entities():
    g = graph99.builtin()
    names = {}
    for alias, items in g.aliases.items():
        if len(alias) < 2 or alias == "airport":
            continue
        for node in items:
            kind, ident = node
            if kind not in BRIDGES and kind != "country":
                continue
            if (
                kind == "country"
                and len(alias) <= 3
                and alias not in ("usa", "uk", "uae")
            ):
                continue
            if kind == "laureate" and " " not in alias:
                continue
            if (
                kind == "airport"
                and alias != str(ident).lower()
                and "airport" not in alias
            ):
                continue
            names.setdefault(alias, set()).add(node)
    return names


def locate(q):
    if not 4 <= len(q) <= 240 or q.startswith("/") or "\n" in q:
        return
    words = geo32.key(re.sub(r"['’]s\b", "", q)).split()
    if not 2 <= len(words) <= 40:
        return
    caps = set(re.findall(r"\b[A-Z]{2,5}\b", q))
    hits = []
    names = entities()
    i = 0
    while i < len(words):
        for end in range(min(len(words), i + 9), i, -1):
            alias = " ".join(words[i:end])
            items = names.get(alias)
            if not items:
                continue
            # An all-caps standards acronym immediately preceding its noun is
            # not a stock or airport code (several such codes actually exist).
            if (
                alias in ("iso", "gics", "iata", "icao")
                and end < len(words)
                and words[end]
                in ("code", "currency", "industry", "sector", "number", "symbol")
            ):
                continue
            valid = []
            for kind, key in items:
                if (
                    kind in ("airport", "ticker")
                    and alias == str(key).lower()
                    and key not in caps
                ):
                    continue
                if kind == "company" and alias in (
                    "on",
                    "it",
                    "all",
                    "a",
                    "an",
                    "at",
                    "in",
                    "the",
                    "and",
                    "is",
                    "go",
                    "or",
                    "to",
                ):
                    continue
                valid.append((kind, key))
            if valid:
                hits.append((i, end, alias, valid))
                i = end
                break
        else:
            i += 1
    if len(hits) != 1:
        return
    i, j, alias, nodes = hits[0]
    return alias, nodes, " ".join(words[:i] + ["entity"] + words[j:])


def lexical(text):
    vector = np.zeros(4096, dtype="f")
    tokens = text.split()
    for token in tokens:
        if token == "entity":
            continue
        for feature in [token, *(token[i : i + 4] for i in range(len(token) - 3))]:
            vector[zlib.crc32(feature.encode()) % len(vector)] += 1
    return vector / max(1, np.linalg.norm(vector))


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def classify(masked, semantic=True):
    m = load()
    x = lexical(masked)
    prefix = "lex"
    if semantic:
        try:
            vector = semantic41.embed([masked])[0]
            x = np.concatenate((x, vector * 1.5))
            prefix = "both"
        except (FileNotFoundError, ImportError):
            pass
    logits = m[prefix + "W"] @ x + m[prefix + "B"]
    prob = np.exp(logits - logits.max())
    prob /= prob.sum()
    i = int(prob.argmax())
    return str(m["classes"][i]), float(prob[i])


def suggest(q, semantic=True):
    match = locate(q)
    if not match:
        return
    alias, nodes, masked = match
    if alias in (
        "not",
        "and",
        "the",
        "for",
        "who",
        "why",
        "are",
        "was",
        "how",
        "can",
        "did",
        "its",
    ):
        return
    # Built-in facts are snapshots, without historical or directional qualifiers.
    if re.search(
        r"\b(?:1[0-9]{3}|20[0-9]{2}|before|after|north|south|east|west|northern|southern|eastern|western|formerly|historical|previously|past|biggest|largest|not|except|ipo|publicly|price|rate|value|bills|worth|exchange rate)\b",
        masked,
    ):
        return
    goal, score = classify(masked, semantic)
    if goal == "founded" and re.search(r"\bwho\b", masked):
        return
    if goal == "other":
        return
    candidates = []
    for kind, key in nodes:
        target = goal
        # A known stock symbol as the entity already supplies the ticker.
        # If the question asks for the other endpoint, traverse in reverse.
        if (
            kind == "ticker"
            and goal == "ticker"
            and re.search(r"\b(company|corporation|firm|business)\b", masked)
        ):
            target = "company"
        path = plan(kind, target)
        if path:
            candidates.append((kind, key, path, target))
    if len(candidates) != 1:
        return
    kind, key, path, goal = candidates[0]
    g = graph99.builtin()
    result = g.follow(alias, path)
    if result and " → " in result:
        return result, score, goal, path


def answer(q, semantic=True):
    try:
        hit = suggest(q, semantic)
    except (FileNotFoundError, ImportError):
        return
    if hit and hit[1] >= 0.55:
        text, score, goal, path = hit
        return text + "\nInferred relation: " + goal
