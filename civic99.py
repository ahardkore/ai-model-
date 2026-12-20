"""Join US congressional and executive service by Bioguide ID, not surname."""

import re, json, gzip
from datetime import date, timedelta
from pathlib import Path
from collections import defaultdict, Counter
from functools import lru_cache
import travel99, geo32, calendar99, bio55

FILE = Path(__file__).parent / "releases/v0.99-civic/service.json.gz"
SOURCE = "Congressional Bioguide IDs · unitedstates/congress-legislators · 869220c"
ROLES = {
    "sen": "US Senate",
    "rep": "US House",
    "prez": "President",
    "viceprez": "Vice President",
}


@lru_cache(1)
def index():
    with gzip.open(FILE, "rt", encoding="utf8") as f:
        data = json.load(f)
    names = defaultdict(set)
    seats = defaultdict(list)
    for bid, p in data.items():
        for name in p["names"]:
            names[geo32.key(name)].add(bid)
        for term in p["terms"]:
            seats[term[0], term[3]].append((bid, term))
    return data, names, seats


def period(text):
    if m := re.fullmatch(r"(?:the )?(\d{1,3})(?:st|nd|rd|th) congress", text):
        n = int(m[1])
        year = 1787 + 2 * n
        if 1 <= n <= 118:
            return (
                f"{year}-03-04" if n <= 73 else f"{year}-01-03",
                f"{year+2}-03-04" if n < 73 else f"{year+2}-01-03",
            )
        return
    if re.fullmatch("[0-9]{4}", text):
        if "1789" <= text <= "2025":
            return text + "-01-01", str(int(text) + 1) + "-01-01"
        return
    try:
        d = calendar99.date(text)
    except ValueError:
        return
    if 1789 <= d.year <= 2025:
        return d.isoformat(), (d + timedelta(days=1)).isoformat()


def overlaps(term, span):
    return term[1] < span[1] and term[2] > span[0]


def state(text):
    for k, v in travel99.states().items():
        if text in (k.lower(), v.lower()):
            return k


def delegation(kind, place, when, district=None):
    code = state(place)
    span = period(when)
    if not code or not span:
        return
    data, _, seats = index()
    people = defaultdict(list)
    for bid, t in seats[kind, code]:
        if overlaps(t, span) and (district is None or district == t[5]):
            people[bid].append(t)
    if not people:
        return
    lines = []
    for bid, terms in sorted(people.items(), key=lambda item: item[1][0][1]):
        parties = " → ".join(dict.fromkeys(t[4] for t in sorted(terms) if t[4]))
        lines.append(
            f"{data[bid]['names'][0]} [{bid}]" + (f" · {parties}" if parties else "")
        )
    return (
        "\n".join(lines)
        + f"\n{ROLES[kind]} · {travel99.states()[code]} · {when} · {SOURCE}"
    )


def member(name, kind=None, when=None):
    data, names, _ = index()
    span = period(when) if when else None
    if when and not span:
        return
    title = re.match(
        r"^(?:us )?(senator|representative|president|vice president|rep|sen)\.? ", name
    )
    name = re.sub(
        r"^(?:us )?(?:senator|representative|president|vice president|rep|sen)\.? ",
        "",
        name,
    )
    ids = names.get(geo32.key(name), set())
    if name.upper() in data:
        ids = {name.upper()}
    matches = []
    for bid in ids:
        if title:
            expected = {"president": "prez", "vice president": "viceprez"}.get(
                title[1], role(title[1])
            )
            if not any(t[0] == expected for t in data[bid]["terms"]):
                continue
        terms = sorted(
            (
                t
                for t in data[bid]["terms"]
                if (t[0] == kind if kind else t[0] in ("sen", "rep"))
                and (not span or overlaps(t, span))
            ),
            key=lambda t: t[1],
        )
        if terms:
            matches.append((bid, terms))
    if len(matches) == 1:
        return matches[0]


def role(word):
    if not word:
        return None
    return "sen" if word.startswith("sen") else "rep"


def detail(hit, field):
    if not hit:
        return
    bid, terms = hit
    p = index()[0][bid]
    start = terms[0][1]
    birth = p["birth"]
    if field == "state":
        value = ", ".join(
            dict.fromkeys(travel99.states().get(t[3], t[3]) for t in terms)
        )
    elif field == "party":
        value = " → ".join(dict.fromkeys(t[4] for t in terms if t[4]))
    elif field == "birth":
        value = birth
    elif field == "age":
        if not birth:
            return
        try:
            value = str(bio55.age(date.fromisoformat(birth), date.fromisoformat(start)))
        except ValueError:
            return
    elif field == "start":
        value = start
    else:
        groups = defaultdict(list)
        for kind, a, b, s, party, district in terms:
            groups[kind, s].append((a, b))
        value = "\n".join(
            f"{ROLES[k]} · {travel99.states().get(s,s)} · first start {dates[0][0]}, last listed end {dates[-1][1]}"
            for (k, s), dates in groups.items()
        )
    if value:
        return f"{value}\n{p['names'][0]} [{bid}] · {SOURCE}"


def breakdown(chamber, when):
    span = period(when)
    if not span:
        return
    # Count people, not term records. For intervals, use first affiliation in the interval.
    first = {}
    for code in travel99.states():
        for bid, term in index()[2][role(chamber), code]:
            if overlaps(term, span):
                item = (term[1], term[4] or "Unspecified")
                if bid not in first or first[bid] > item:
                    first[bid] = item
    counts = Counter(party for _, party in first.values())
    if not counts:
        return
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    values = ", ".join(f"{party}: {n}" for party, n in ordered)
    return f"{chamber.title()} · {values}"


def composition(q):
    m = re.fullmatch(
        r"(?:what was the party (?:breakdown|composition) of|which party had (?:the )?most members in) (?:the )?(?:us )?(house and senate|house|senate) (?:on|during|in) (.+)",
        q,
    )
    if not m:
        return
    rows = [breakdown(chamber, m[2]) for chamber in m[1].split(" and ")]
    if not all(rows):
        return
    return (
        "\n".join(rows)
        + f"\n{m[2]} · distinct state members, first listed party in period; not caucus control or seat totals · {SOURCE}"
    )


def answer(text):
    if len(text) > 240 or text.startswith("/"):
        return
    q = " ".join(
        text.lower()
        .replace("u.s.", "us")
        .replace("united states", "us")
        .replace("’", "'")
        .split()
    ).rstrip("?.!")
    if q.startswith(("what was the party", "which party had")):
        return composition(q)
    if m := re.fullmatch(
        r"(?:what|which) state did the (?:us )?(vice president|president) (?:in|on) (.+?) (?:previously )?represent in the (?:us )?(senate|house)",
        q,
    ):
        span = period(m[2])
        office = "prez" if m[1] == "president" else "viceprez"
        if not span:
            return
        import history99

        holders = {
            name
            for a, b, name, _ in history99.terms()[office]
            if a < span[1] and b > span[0]
        }
        if len(holders) > 1:
            return "More than one officeholder in this period. Please specify a date."
        people = {bid for bid, t in index()[2][office, ""] if overlaps(t, span)}
        if len(people) != 1:
            return
        bid = people.pop()
        start = min(
            t[1]
            for t in index()[0][bid]["terms"]
            if t[0] == office and overlaps(t, span)
        )
        terms = [
            t for t in index()[0][bid]["terms"] if t[0] == role(m[3]) and t[2] <= start
        ]
        if terms:
            return detail((bid, terms), "state")
        return
    if m := re.fullmatch(
        r"who (?:were|was) (?:the )?(?:us )?senators? (?:from|for|of) (.+?) (?:during|in|on) (.+)",
        q,
    ):
        return delegation("sen", *m.groups())
    if m := re.fullmatch(
        r"who (?:were|was) (.+?)'s (?:us )?senators? (?:during|in|on) (.+)", q
    ):
        return delegation("sen", *m.groups())
    if m := re.fullmatch(
        r"who represented (.+?)(?:'s (at-large|\d{1,2})(?:st|nd|rd|th)?(?: congressional)? district)? in the (?:us )?(house|senate) (?:during|in|on) (.+)",
        q,
    ):
        if m[2] and m[3] == "senate":
            return
        return delegation(
            role(m[3]), m[1], m[4], int(m[2].replace("at-large", "0")) if m[2] else None
        )
    if m := re.fullmatch(
        r"(?:which|what) state did (.+?) represent(?: in (?:the )?(?:us )?(senate|house|congress))?(?: (?:in|on|during) (.+))?",
        q,
    ):
        return detail(
            member(m[1], role(m[2]) if m[2] != "congress" else None, m[3]), "state"
        )
    if m := re.fullmatch(
        r"(?:what|which) (?:political )?party (?:was|did) (.+?) (?:in|belong to) (?:in |on |during )?(.+)",
        q,
    ):
        return detail(member(m[1], when=m[2]), "party")
    if m := re.fullmatch(r"when was ((?:us )?(?:senator|representative) .+) born", q):
        return detail(member(m[1], "sen" if "senator " in m[1] else "rep"), "birth")
    if m := re.fullmatch(
        r"(when did|how old was) (.+?) (?:when (?:he|she|they) )?(?:first )?(?:enter|join|entered|joined) (?:the )?(?:us )?(senate|house|congress)",
        q,
    ):
        return detail(
            member(m[2], role(m[3]) if m[3] != "congress" else None),
            "age" if m[1] == "how old was" else "start",
        )
    if m := re.fullmatch(
        r"(?:when did (.+?) serve in (?:the )?(?:us )?(congress|senate|house)|(?:show )?congressional (?:service|history) (?:of|for) (.+))",
        q,
    ):
        return detail(
            member(m[1] or m[3], role(m[2]) if m[2] != "congress" else None), "service"
        )
