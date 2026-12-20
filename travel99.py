"""Offline city and airport resolution. Keep city names and airport codes distinct."""

from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from math import asin, cos, radians, sin, sqrt
import re, gzip, json
import geo32, zipfile, zlib

ROOT = Path(__file__).parent / "releases/v0.99-travel"
AIR = "OurAirports · d1f7235"
GEO = "GeoNames · geonamescache 3.0.0"


class City(NamedTuple):
    name: str
    country: str
    admin: str
    lat: float
    lon: float
    zone: str
    ident: int


class Airport(NamedTuple):
    name: str
    municipality: str
    country: str
    lat: float
    lon: float
    icao: str
    scheduled: bool
    kind: str
    code: str


def load(name):
    with gzip.open(ROOT / name, "rt", encoding="utf8") as f:
        return json.load(f)


def bucket(key):
    return zlib.crc32(key.encode()) % 128


@lru_cache(8)
def cities(shard):
    index = defaultdict(list)
    with zipfile.ZipFile(ROOT / "cities.zip") as f:
        for row in json.loads(f.read(str(shard))):
            index[geo32.key(row[0])].append(City(*row))
    return index


@lru_cache(1)
def states():
    return load("states.json.gz")


@lru_cache(1)
def airports():
    codes = {}
    names = defaultdict(set)
    for code, row in load("airports.json.gz").items():
        p = Airport(*row, code)
        codes[code] = p
        for key in (
            p.name,
            re.sub(r" (?:International )?Airport$", "", p.name),
            p.icao,
        ):
            if key:
                names[geo32.key(key)].add(p)
    return codes, names


def country(code):
    return geo32.atlas()[0].get(code, {}).get("name", code)


def city_candidates(text):
    name, *area = [part.strip() for part in text.split(",")]
    key = geo32.key(name)
    if key == "new york":
        key = "new york city"
    rows = cities(bucket(key)).get(key, [])
    for region in area:
        r = geo32.resolve(region)
        key = geo32.key(region)
        rows = [
            c
            for c in rows
            if (r and r["alpha2"] == c.country)
            or (
                c.country == "US"
                and key
                and key in (c.admin.lower(), geo32.key(states().get(c.admin, "")))
            )
        ]
    return rows


def port(text):
    codes, names = airports()
    code = text.upper()
    if code in codes:
        return codes[code]
    hits = names.get(geo32.key(text))
    if hits and len(hits) == 1:
        return next(iter(hits))


def label(p):
    if isinstance(p, Airport):
        return f"{p.code} ({p.name})"
    state = states().get(p.admin) if p.country == "US" else None
    return ", ".join(filter(None, [p.name, state, country(p.country)]))


def city(text):
    rows = city_candidates(text)
    if len(rows) == 1:
        return rows[0]
    if rows:
        return (
            "Which city? "
            + "; ".join(label(p) for p in rows[:6])
            + ". Add a country or US state after a comma."
        )


def distance(a, b):
    h = (
        sin(radians(a.lat - b.lat) / 2) ** 2
        + cos(radians(a.lat))
        * cos(radians(b.lat))
        * sin(radians(a.lon - b.lon) / 2) ** 2
    )
    return 12742.0176 * asin(sqrt(min(1, h)))


def endpoint(text):
    if text.isupper() and re.fullmatch("[A-Z]{3}", text):
        return port(text)
    if text.lower().endswith(" airport"):
        return port(text) or port(text[:-8])
    return city(text)


@lru_cache(1)
def nearby_zones():
    out = defaultdict(list)
    codes = airports()[0]
    for code, (zone, ident) in load("zones.json.gz").items():
        p = codes[code]
        for part in re.split(r" / |,|\(", p.municipality):
            if not part.strip():
                continue
            out[geo32.key(part), p.country].append((zone, code, ident))
            if "," in p.municipality:
                break
    return out


def zone_fallback(text):
    # Only use a municipality proxy when the country is explicit.
    name, sep, region = text.partition(",")
    if not sep:
        return
    r = geo32.resolve(region)
    if not r:
        return
    matches = nearby_zones().get((geo32.key(name), r["alpha2"]), [])
    if len({row[0] for row in matches}) == 1:
        zone, code, ident = matches[0]
        return f"{zone}\nEstimated near {code} airport · {AIR} + {GEO} #{ident}"


def convert(stamp, origin, destination):
    a, b = city(origin), city(destination)
    if not a or not b:
        return
    if isinstance(a, str):
        return a
    if isinstance(b, str):
        return b
    try:
        source, target = ZoneInfo(a.zone), ZoneInfo(b.zone)
        local = datetime.strptime(stamp, "%Y-%m-%d %H:%M")
        # Validate both sides of clock changes by round-tripping via UTC.
        times = set()
        for fold in (0, 1):
            utc = local.replace(tzinfo=source, fold=fold).astimezone(timezone.utc)
            if utc.astimezone(source).replace(tzinfo=None) == local:
                times.add(utc)
        if not times:
            return f"{stamp} does not exist in {a.zone} because of a clock change."
        values = [
            t.astimezone(target).strftime("%Y-%m-%d %H:%M %z") for t in sorted(times)
        ]
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        return
    result = (
        values[0] if len(values) == 1 else "Repeated local time: " + " or ".join(values)
    )
    return f"{result}\n{a.zone} → {b.zone} · {GEO} · system time zones"


def route(text):
    q = text.strip().rstrip("?.!").strip()
    if len(q) > 220 or not q or q.startswith("/"):
        return
    if m := re.fullmatch(
        r"convert (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) (?:from|in) (.+?) to (.+)", q, re.I
    ):
        return convert(*m.groups())
    if m := re.fullmatch(
        r"(?:(?:what is (?:the )?)?(?:straight[- ]line |great[- ]circle |flight )?distance (?:from|between)|how far is|how many (?:miles|kilometers|kilometres) (?:is it )?(?:from|between)) (.+?) (?:and|to|from) (.+?)(?: in (?:km|mi|miles|kilometers|kilometres))?",
        q,
        re.I,
    ):
        a, b = map(endpoint, m.groups())
        if not a or not b:
            return
        if isinstance(a, str):
            return a
        if isinstance(b, str):
            return b
        km = distance(a, b)
        mi = km / 1.609344
        units = (
            f"{km:.1f} km ({mi:.1f} miles)"
            if not re.search(r"(?:^how many miles | in (?:miles|mi)$)", q, re.I)
            else f"{mi:.1f} miles ({km:.1f} km)"
        )
        source = " + ".join(
            dict.fromkeys(AIR if isinstance(x, Airport) else GEO for x in (a, b))
        )
        return f"{units}\nGreat-circle estimate · {label(a)} ↔ {label(b)} · {source}"
    if m := re.fullmatch(
        r"(?:what is (?:the )?)?(?:nearest|closest) (?:scheduled |commercial )?airport (?:to|near) (.+)",
        q,
        re.I,
    ):
        c = city(m[1])
        if not isinstance(c, City):
            return c
        km, code = min(
            (distance(c, p), p.code)
            for p in airports()[0].values()
            if p.scheduled and p.kind.endswith("_airport")
        )
        p = airports()[0][code]
        return f"{label(p)}\n{km:.1f} km straight line from {label(c)} · nearest listed scheduled airport · {GEO} + {AIR}"
    # Airport codes are IATA unless the question explicitly requests ICAO.
    q = re.sub(
        r"^(?:what(?: is|'s) (?:the )?)?airport code (?:of|for) ",
        "IATA code for ",
        q,
        flags=re.I,
    )
    q = re.sub(
        r"^(?:what(?: is|'s) (?:the )?)?(icao|iata) (?:for|of) ",
        r"\1 code for ",
        q,
        flags=re.I,
    )
    q = re.sub(
        r"^in (which|what) country is (.+?)(?: located)?$",
        r"\1 country is \2 in",
        q,
        flags=re.I,
    )
    if m := re.fullmatch(
        r"(?:what|which) (?:airport|airfield) (?:is|has (?:the )?(?:iata )?code|uses (?:the )?(?:iata )?code) (?:iata |code )?([a-z]{3,4})|(?:what is (?:the )?)?(iata|icao)(?: airport)? code (?:for|of) (.+)|(?:what|which) (city|country) (?:is|does) (?:airport )?([a-z]{3,4})(?: airport)? (?:serve|in|located in)",
        q,
        re.I,
    ):
        code = m[5]
        if code and not (
            code.isupper()
            or re.search(r"\bairport\b", q, re.I)
            or q.lower().endswith(" serve")
        ):
            code = ""
        p = port(m[1] or m[3] or code) if m[1] or m[3] or code else None
        field = (m[2] or m[4] or "name").lower()
        if p:
            value = {
                "name": p.name,
                "icao": p.icao,
                "iata": p.code,
                "city": p.municipality,
                "country": country(p.country),
            }[field]
            if value:
                return f"{value}\n{label(p)} · {AIR}"
        if not m[4]:
            return
    if m := re.fullmatch(
        r"(?:what|which) (country|state|time ?zone) is (.+?) (?:in|located in)|(?:what (?:is|are) (?:the )?)?(time ?zone|coordinates|latitude|longitude) (?:of|for|in) (.+)",
        q,
        re.I,
    ):
        field = (m[1] or m[3]).lower().replace(" ", "")
        name = m[2] or m[4]
        if field == "timezone":
            rows = city_candidates(name)
            if not rows:
                return zone_fallback(name)
            if len(rows) > 1 and len({c.zone for c in rows}) == 1:
                return f"{rows[0].zone}\nAll {len(rows)} matching places · {GEO}"
        c = city(name)
        if not isinstance(c, City):
            return c
        value = {
            "country": country(c.country),
            "state": states().get(c.admin) if c.country == "US" else None,
            "timezone": c.zone,
            "coordinates": f"{c.lat}, {c.lon}",
            "latitude": str(c.lat),
            "longitude": str(c.lon),
        }[field]
        if value:
            return f"{value}\n{label(c)} · {GEO} #{c.ident}"
