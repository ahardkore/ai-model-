"""Resolve a country via its capital, then join to another atlas field."""

import re
import geo32

SOURCE = "mledoze/countries · 6c664e0 · ODbL"


def capital(city):
    rows, _, _, cities = geo32.atlas()
    ids = cities.get(geo32.key(city), set())
    return rows[next(iter(ids))] if len(ids) == 1 else None


def previous(recent):
    if not recent:
        return None
    q, answer = recent[0]
    if not answer.endswith(SOURCE):
        return None
    if m := re.search(r"\nCountry: (\w{2}) · ", answer):
        return geo32.atlas()[0].get(m[1])
    text = geo32.key(q.removeprefix("/geo "))
    if m := re.fullmatch(r"(?:what|which) country has (.+) as its capital", text):
        return capital(m[1])
    if not geo32.lookup(text):
        return None
    for marker in (" of ", " for ", " in ", " border ", " neighbor ", " neighbour "):
        if marker in text:
            row = geo32.resolve(text.partition(marker)[2])
            if row:
                return row


def resolve(text, recent=()):
    q = geo32.key(text)
    country = None
    if m := re.fullmatch(
        r"(.+?) (?:the )?country (?:whose capital is|with (?:the )?capital(?: city)?(?: of)?) (.+)",
        q,
    ):
        country = capital(m[2])
        prefix = m[1]
    elif m := re.fullmatch(r"(.+?) (?:there|it|that country|this country)", q):
        country = previous(recent)
        prefix = m[1]
    elif m := re.fullmatch(
        r"(?:what (?:is|are) |whats )?its (capital|currenc(?:y|ies)|languages?|region|subregion|iso code|official name|borders)",
        q,
    ):
        country = previous(recent)
        prefix = m[1] + " of"
    else:
        return None
    if not country:
        return None
    prefix = re.sub(r"^(?:and |how about |what about )", "", prefix)
    if re.fullmatch(
        r"(?:what|which) currenc(?:y|ies) (?:is|are) used|what currency do they use",
        prefix,
    ):
        prefix = "currency of"
    if re.fullmatch(
        r"(?:what|which) languages? (?:is|are) spoken|what languages do they speak",
        prefix,
    ):
        prefix = "languages of"
    values = geo32.lookup(prefix + " " + country["alpha3"])
    if values:
        return country, values


def route(text, recent=()):
    hit = resolve(text, recent)
    if hit:
        country, values = hit
        return (
            "Linked geography",
            f"{country['name']}: {', '.join(values)}\nCountry: {country['alpha2']} · {SOURCE}",
        )
