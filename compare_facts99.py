"""Resolve entities, compare commensurate measurements, then project the answer."""

from functools import lru_cache
from pathlib import Path
import json, re
import geo32, reference85

ROOT = Path(__file__).parent / "releases/v0.99"
ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
UNITS = {
    "area": "km²",
    "population": "people",
    "projected": "people",
    "height": "m above sea level",
    "diameter": "km equatorial diameter",
    "mass": "× 10²⁴ kg",
    "distance_from_sun": "million km from the Sun (orbital average scale)",
    "mean_temperature": "°C mean",
    "orbital_period": "Earth days per orbit",
    "density": "kg/m³",
}
COMPARISONS = {
    "larger": "size",
    "bigger": "size",
    "smaller": "-size",
    "more populous": "population",
    "less populous": "-population",
    "higher": "height",
    "taller": "height",
    "hotter": "mean_temperature",
    "colder": "-mean_temperature",
    "heavier": "mass",
    "denser": "density",
    "closer to the sun": "-distance_from_sun",
    "farther from the sun": "distance_from_sun",
}
RANKS = {
    "largest": "size",
    "biggest": "size",
    "smallest": "-size",
    "most populous": "population",
    "most populated": "population",
    "least populous": "-population",
    "highest": "height",
    "tallest": "height",
    "hottest": "mean_temperature",
    "coldest": "-mean_temperature",
    "most massive": "mass",
    "densest": "density",
    "closest": "-distance_from_sun",
    "nearest": "-distance_from_sun",
    "farthest": "distance_from_sun",
    "furthest": "distance_from_sun",
}


@lru_cache(None)
def table(name):
    return json.loads((ROOT / (name + ".json")).read_bytes())


def region(row):
    if row["region"] == "Americas":
        return (
            "South America" if row["subregion"] == "South America" else "North America"
        )
    return row["region"]


def country(row):
    code = row["alpha3"]
    values = {"area": reference85.data("areas").get(code)}
    pop = reference85.data("population").get(code)
    if pop and pop[0] == "2025":
        values["population"] = pop[1]
    if code in table("un"):
        values["projected"] = table("un")[code]
    return row["name"], values


def entity(name):
    name = geo32.key(name)
    for planet, values in table("planets").items():
        if planet.casefold() == name:
            return planet, values
    for peak, value in table("peaks").items():
        if name in (geo32.key(peak), geo32.key(peak).removeprefix("mount ")):
            return peak, {"height": value}
    aliases = {"turkey": "TUR", "fiji islands": "FJI", "u s virgin islands": "VIR"}
    row = geo32.resolve(aliases.get(name, name))
    if row:
        return country(row)


def order(items, spec):
    field = spec.lstrip("-")
    if field == "population" and any("population" not in v for _, v in items):
        field = "projected"
    if field == "size":
        field = "diameter" if "diameter" in items[0][1] else "area"
    if any(values.get(field) is None for _, values in items):
        return None
    return field, sorted(
        ((name, values[field]) for name, values in items),
        key=lambda x: x[1],
        reverse=not spec.startswith("-"),
    )


def describe(field, pairs):
    source = {
        "area": "mledoze atlas",
        "population": "World Bank 2025",
        "projected": "UN WPP 2024, medium projection for 2025",
        "height": "HighestMountains snapshot",
    }.get(field, "NASA planetary fact sheet snapshot")
    return (
        "; ".join(
            f"{name}: {int(n) if int(n)==n else n:,} {UNITS[field]}"
            for name, n in pairs
        )
        + f" [{source}]"
    )


def compare(q):
    if not (" or " in q or " and " in q):
        return
    # Match the complete relation rather than splitting names at internal spaces.
    for relation, spec in COMPARISONS.items():
        prefix = re.match(
            r"(?:which|what)(?: (country|planet|mountain))? is " + relation + " ", q
        )
        if not prefix:
            continue
        for sep in (" or ", " and "):
            for split in re.finditer(sep, q[prefix.end() :]):
                tail = q[prefix.end() :]
                a = entity(tail[: split.start()])
                b = entity(tail[split.end() :])
                if not a or not b:
                    continue
                kind = prefix[1]
                if (
                    kind
                    and {"planet": "diameter", "mountain": "height", "country": "area"}[
                        kind
                    ]
                    not in a[1]
                ):
                    continue
                result = order([a, b], spec)
                if not result:
                    continue
                field, pairs = result
                return ("Tie — " if pairs[0][1] == pairs[1][1] else "") + describe(
                    field, pairs
                )


def rank(q):
    m = re.fullmatch(
        r"(?:what|which|who) is (?:the )?(?:(capital|currency) of (?:the )?)?(?:("
        + "|".join(ORDINALS)
        + r") )?(.+?) (planet|country|mountain|peak)(?: (?:in|on|to|from) (.+))?",
        q,
    )
    if not m:
        return
    project, ordinal, adj, kind, scope = m.groups()
    spec = RANKS.get(adj)
    if not spec or (project and kind != "country"):
        return
    scope = re.sub("^(?:the|our) ", "", scope or "")
    if kind == "country":
        countries = [
            r
            for r in geo32.atlas()[0].values()
            if r["alpha3"] in table("countries")
            and scope in ("", "world", "earth", region(r).casefold())
        ]
        items = [country(r) for r in countries]
        if spec.endswith("population"):
            items = [r for r in items if "population" in r[1]]
    elif kind == "planet":
        if scope not in ("", "solar system", "sun") or (
            scope == "sun"
        ) != spec.endswith("distance_from_sun"):
            return
        items = list(table("planets").items())
    else:
        if scope not in ("", "earth", "world") or spec != "height":
            return
        items = [(name, {"height": value}) for name, value in table("peaks").items()]
    n = ORDINALS.index(ordinal) if ordinal else 0
    if n >= len(items):
        return
    result = order(items, spec)
    if not result:
        return
    field, pairs = result
    name, value = pairs[n]
    matched = [p for p in pairs if p[1] == value]
    answer = describe(field, matched)
    if project:
        if len(matched) != 1:
            return
        row = next(r for r in countries if r["name"] == name)
        values = (
            row["capital"] if project == "capital" else list(row["currency"].values())
        )
        if not values:
            return
        answer = ", ".join(values) + " — " + answer
    if field == "population":
        answer += " (among countries with recorded data)"
    return answer


def route(text):
    if text.startswith("/") or len(text) > 240:
        return
    q = geo32.key(text.replace("What's ", "What is ").replace("what's ", "what is "))
    if not q.startswith(("what ", "which ", "how ", "is ")):
        return
    if q in (
        "how many planets are there in the solar system",
        "how many planets are in our solar system",
        "how many planets are in the solar system",
    ):
        return (
            "Planetary facts",
            str(len(table("planets")))
            + " planets: "
            + ", ".join(table("planets"))
            + ".",
        )
    if m := re.fullmatch(
        r"is (.+?) (larger|bigger|smaller|more populous|less populous|higher|taller|hotter|colder|heavier|denser) than (.+)",
        q,
    ):
        a = entity(m[1])
        b = entity(m[3])
        result = a and b and order([a, b], COMPARISONS[m[2]])
        if result:
            field, pairs = result
            yes = pairs[0][0] == a[0] and pairs[0][1] != pairs[1][1]
            return "Comparison", ("Yes — " if yes else "No — ") + describe(field, pairs)
    if m := re.fullmatch(
        r"which (?:planet )?is (closest|nearest|farthest|furthest) (to|from) the sun", q
    ):
        q = f"which is the {m[1]} planet {m[2]} the sun"
    if m := re.fullmatch(r"which (country|planet|mountain) is (?:the )?(.+)", q):
        if m[2] in RANKS:
            q = f"which is the {m[2]} {m[1]}"
    q = re.sub(
        r"^which (country|planet) has the (largest|smallest) population",
        lambda m: "which is the "
        + ("most" if m[2] == "largest" else "least")
        + " populous "
        + m[1],
        q,
    )
    q = re.sub(
        r"^which (country|planet) is the (\w+) in ", r"which is the \2 \1 in ", q
    )
    q = re.sub(
        r"^which (?:country )?has (?:more people|a larger population) ",
        "which is more populous ",
        q,
    )
    if hit := compare(q) or rank(q):
        return "Comparison", hit
