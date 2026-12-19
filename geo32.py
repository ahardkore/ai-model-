"""Offline country and territory facts with explicit ambiguity handling."""

import re, json, unicodedata
from pathlib import Path
from collections import defaultdict
from functools import lru_cache

DATA = Path(__file__).resolve().parent / "releases/v0.32/atlas.json"


def key(text):
    s = "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    )
    return " ".join(
        re.findall(r"\w+", s.replace("&", " and ").replace("'", "").replace("’", ""))
    ).removeprefix("the ")


@lru_cache(1)
def atlas():
    rows = json.loads(DATA.read_bytes())
    main = defaultdict(set)
    aliases = defaultdict(set)
    cities = defaultdict(set)
    for code, r in rows.items():
        for name in (r["name"], code, r["alpha3"], r["official"]):
            main[key(name)].add(code)
        for name in r["aliases"]:
            aliases[key(name)].add(code)
        for city in r["capital"]:
            cities[key(city)].add(code)
    return rows, main, aliases, cities


def resolve(name):
    rows, main, aliases, _ = atlas()
    k = key(name)
    ids = main.get(k) or aliases.get(k)
    return rows[next(iter(ids))] if k and ids and len(ids) == 1 else None


def lookup(q):
    rows, _, _, cities = atlas()
    text = key(q)
    if m := re.fullmatch(r"(?:which|what) country has (.+) as its capital", text):
        ids = cities.get(key(m[1]), set())
        return [rows[next(iter(ids))]["name"]] if len(ids) == 1 else []
    if m := re.fullmatch(
        r"(?:which|what) countries (?:border|neighbour|neighbor) (.+)", text
    ):
        field, name = "borders", m[1]
    elif m := re.fullmatch(
        r"(?:what |which )?currenc(?:y|ies) (?:is |are )?used in (.+)", text
    ):
        field, name = "currency", m[1]
    elif m := re.fullmatch(
        r"(?:what |which )?languages? (?:are |is )?spoken in (.+)", text
    ):
        field, name = "languages", m[1]
    elif m := re.fullmatch(
        r"(?:(?:what is|what are|whats|name|tell me) )?(?:the )?(capital(?: city)?|capitals|currenc(?:y|ies)|languages?|borders|region|subregion|iso code|official name) (?:of|for) (.+)",
        text,
    ):
        field, name = m.groups()
    else:
        return []
    r = resolve(name)
    if not r:
        return []
    if field.startswith("capital"):
        return r["capital"]
    if field.startswith("currenc"):
        return [f"{v} ({k})" for k, v in r["currency"].items()]
    if field.startswith("language"):
        return r["languages"]
    if field == "borders":
        return sorted(rows[c]["name"] for c in r["borders"])
    if field == "iso code":
        return [r["alpha2"], r["alpha3"]]
    return (
        [r["official" if field == "official name" else field]]
        if r.get("official" if field == "official name" else field)
        else []
    )


def respond(q):
    values = lookup(q)
    if not values and (r := resolve(q)):
        values = [
            r["name"],
            r["alpha2"],
            r["alpha3"],
            r["region"],
            *r["capital"],
            *r["currency"],
        ]
    if not values:
        return "No unique country or listed value. Try /geo capital of Japan or /geo which countries border Germany?"
    return ", ".join(values) + " — mledoze/countries · 6c664e0 · ODbL"
