"""Typed offline relations. A path retains its entity IDs and one proof per result."""

from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import json, re
import geo32, travel99, packs08

ROOT = Path(__file__).parent / "releases/v0.99-graph"
HELP = "Use /graph ENTITY > relation > ^reverse relation (1–6 steps). For a custom pack: /graph pack:SLUG ENTITY > relation"


class Graph:
    def __init__(self, normalize=geo32.key):
        self.normalize = normalize
        self.labels = {}
        self.aliases = defaultdict(set)
        self.links = defaultdict(dict)
        self.relations = set()

    def node(self, kind, key, label, *aliases):
        node = (kind, key)
        self.labels.setdefault(node, label)
        for name in (label, *aliases):
            if name:
                self.aliases[self.normalize(name)].add(node)
        return node

    def edge(self, left, relation, right, source):
        rel = relation.casefold()
        self.relations.add(rel)
        self.links[left, rel][right] = source
        self.links[right, "^" + rel][left] = source

    def fact(self, left, rel, value, source):
        if value:
            self.edge(left, rel, self.node(rel, value, value), source)

    def query(self, entity, relations):
        # A listed security is identified by its ticker. Resolve it explicitly
        # rather than assigning company properties to the security itself.
        if (
            relations
            and relations[0] in ("headquarters", "founded", "industry", "sector")
            and re.fullmatch(r"[A-Z]{1,5}(?:\.[A-Z])?", entity)
            and ("ticker", entity) in self.labels
        ):
            return self.follow(entity, ["^ticker", *relations])
        if relations == ["ticker", "exchange"] and ("ticker", entity) in self.labels:
            return self.follow(entity, ["exchange"])
        return self.follow(entity, relations)

    def follow(self, entity, relations):
        if not relations or len(relations) > 6:
            return
        starts = [
            n
            for n in self.aliases.get(self.normalize(entity), ())
            if (n, relations[0].removeprefix("earliest ")) in self.links
        ]
        if not starts:
            return
        if len(starts) > 1:
            choices = sorted(f"{self.labels[n]} ({n[0]} {n[1]})" for n in starts)
            return "Ambiguous starting point: " + "; ".join(choices[:8])
        paths = {starts[0]: []}
        missing = False
        for requested in relations:
            rel = requested.removeprefix("earliest ")
            following = {}
            for node, proof in paths.items():
                if (node, rel) not in self.links:
                    missing = True
                for target, src in self.links.get((node, rel), {}).items():
                    if target in following:
                        continue
                    if len(following) >= 256:
                        return "Too many branches; narrow the starting point."
                    following[target] = proof + [(node, rel, target, src)]
            if not following:
                return
            if requested != rel:
                dates = {}
                for target in following:
                    years = self.links.get((target, "year"), {})
                    if len(years) != 1:
                        return
                    year = self.labels[next(iter(years))]
                    if not re.fullmatch("[0-9]{4}", year):
                        return
                    dates[target] = year
                earliest = min(dates.values())
                following = {
                    n: path[:-1] + [(path[-1][0], requested, n, path[-1][3])]
                    for n, path in following.items()
                    if dates[n] == earliest
                }
            paths = following
        results = sorted(paths, key=lambda n: (self.labels[n].casefold(), n))
        lines = []
        for n in results[:12]:
            for a, r, b, s in paths[n]:
                row = f"{self.labels[a]} → {r} → {self.labels[b]} [{s}]"
                if row not in lines:
                    lines.append(row)
        head = "; ".join(self.labels[n] for n in results[:12])
        if len(results) > 12:
            head += f" … (12 of {len(results)})"
        if missing:
            lines.append("Partial result: some branches lack a recorded link.")
        return head + "\n" + "\n".join(lines)


@lru_cache(1)
def builtin():
    g = Graph()
    rows = geo32.atlas()[0]
    countries = {}
    for code, row in rows.items():
        node = countries[code] = g.node(
            "country",
            code,
            row["name"],
            code,
            row["alpha3"],
            row["official"],
            *row["aliases"],
        )
        source = "mledoze/countries · " + code
        for city in row["capital"]:
            g.fact(node, "capital", city, source)
        for currency, name in row["currency"].items():
            g.edge(
                node, "currency", g.node("currency", currency, name, currency), source
            )
            g.fact(node, "currency code", currency, source)
        for lang in row["languages"]:
            g.fact(node, "language", lang, source)
        for key in ("region", "subregion"):
            g.fact(node, key, row[key], source)
    for code, row in rows.items():
        for other in row["borders"]:
            target = geo32.resolve(other)
            if target:
                g.edge(
                    countries[code],
                    "neighbor",
                    countries[target["alpha2"]],
                    "mledoze/countries · " + code,
                )
    for p in travel99.airports()[0].values():
        if p.country in countries:
            node = g.node(
                "airport",
                p.code,
                p.code,
                p.icao,
                p.name,
                p.code + " airport",
                "airport " + p.code,
            )
            g.edge(node, "airport country", countries[p.country], travel99.AIR)
    for ident, name, code, historic, year, category in json.loads(
        (ROOT / "laureates.json").read_text(encoding="utf8")
    ):
        if not name:
            continue
        person = g.node("laureate", ident, name, "Nobel " + ident)
        event = g.node(
            "award",
            (year, category),
            f"{year} Nobel Prize in {category}",
            f"{category} Nobel Prize in {year}",
            f"{year} Nobel {category} Prize",
        )
        ref = "Nobel · ihuertaz · ID " + ident
        series = g.node(
            "series",
            category,
            "Nobel Prize in " + category,
            "Nobel Prize for " + category,
            "Nobel " + category + " Prize",
        )
        g.edge(series, "edition", event, "Nobel · ihuertaz · " + year)
        g.fact(event, "year", year, "Nobel · ihuertaz · " + category)
        g.edge(event, "winner", person, ref)
        if code in countries:
            g.edge(
                person,
                "birth country",
                countries[code],
                ref + " · " + historic + " · modern borders",
            )
    for symbol, name, sector, industry, hq, founded, exchange, cik in json.loads(
        (ROOT / "companies.json").read_text(encoding="utf8")
    ):
        base = re.sub(r" \(Class [A-Z]\)$", "", name)
        short = re.sub(
            r",? (?:Inc\.?|Corp\.?|Corporation|plc|Company|Ltd\.?)$",
            "",
            base,
            flags=re.I,
        )
        company = g.node("company", cik, base, short, name)
        ref = "Wikipedia · S&P 500 · " + symbol
        ticker = g.node("ticker", symbol, symbol)
        g.edge(company, "ticker", ticker, ref)
        g.fact(ticker, "exchange", exchange, ref)
        for rel, value in [
            ("sector", sector),
            ("industry", industry),
            ("headquarters", hq),
            ("founded", founded),
        ]:
            g.fact(company, rel, value, ref)
    return g


def custom(path, slug):
    if not Path(path).is_file():
        return
    with packs08.connect(path) as db:
        rows = db.execute(
            "SELECT subject,relation,value,ref FROM facts WHERE pack=? LIMIT 10001",
            (slug,),
        ).fetchall()
    return triples(
        [(s, r, v, slug + (" · " + ref if ref else "")) for s, r, v, ref in rows]
    )


def library(path, session):
    import books, book_graph, sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path)) as db, db:
        books.init(db)
        book_graph.ensure(db, session)
        records = db.execute(
            """SELECT e.subject,e.relation,e.value,b.name,e.seq,e.evidence
            FROM edges e JOIN books b ON e.book=b.id AND e.session=b.session
            WHERE e.session=? LIMIT 10001""",
            (session,),
        ).fetchall()
    return triples(
        [
            (s, r, v, f"{name} #{seq}: {sentence}")
            for s, r, v, name, seq, sentence in records
        ]
    )


def triples(rows):
    if not rows or len(rows) > 10000:
        return
    g = Graph(packs08.norm)
    for s, r, v, ref in rows:
        g.edge(
            g.node("pack", packs08.norm(s), s),
            r,
            g.node("pack", packs08.norm(v), v),
            ref,
        )
    return g


# Each phrase is a relation, not a separate query handler. Inner links run first.
PHRASES = {
    "company with ticker": "^ticker",
    "company with the ticker": "^ticker",
    "company with symbol": "^ticker",
    "stock symbol": "ticker",
    "ticker symbol": "ticker",
    "founding year": "founded",
    "country of birth": "birth country",
    "country of airport": "airport country",
    "country containing airport": "airport country",
    "home country of airport": "airport country",
    "winners": "winner",
    "nobel prizes": "^winner",
    "languages": "language",
    "neighbors": "neighbor",
}


def parse(text, relations):
    value = re.sub(
        r"^(?:(?:what|who|which) (?:is|was|are|were) |tell me )?(?:the )?",
        "",
        text,
        flags=re.I,
    )
    phrases = {r: r for r in relations}
    if "ticker" in phrases and "airport country" in phrases:
        phrases.update(PHRASES)
    chain = []
    for _ in range(6):
        for phrase in sorted(phrases, key=len, reverse=True):
            if not value.casefold().startswith(phrase + " "):
                continue
            tail = value[len(phrase) :].strip()
            if (
                phrase.startswith("company with ")
                or phrase.endswith("of airport")
                or phrase == "country containing airport"
            ):
                m = re.fullmatch(r"(.+)", tail)
            else:
                m = re.fullmatch(r"(?:of|for) (?:the )?(.+)", tail, re.I)
            if m:
                chain.append(phrases[phrase])
                value = m[1]
                break
        else:
            break
    return value, chain[::-1]


def answer(text, path, db=None, session=None):
    q = text.strip().rstrip("?!").strip()
    explicit = q.startswith("/graph ")
    if len(q) > 480:
        return HELP if explicit else None
    if explicit:
        q = q[7:].strip()
        g = None
        if q.startswith("books ") and db is not None:
            g = library(db, session)
            q = q[6:].strip()
            if not g:
                return "No book relations in this session or more than 10,000 facts."
        elif m := re.fullmatch(r"pack:([a-z0-9_-]+) (.+)", q):
            g = custom(path, m[1])
            q = m[2]
            if not g:
                return "Select an installed pack with 1–10,000 facts."
        else:
            g = builtin()
        if q.casefold() == "relations":
            return (
                "Available relations: "
                + ", ".join(sorted(g.relations))
                + "\nPrefix a relation with ^ to follow it backwards."
            )
        if ">" in q:
            start, *links = map(str.strip, q.split(">"))
            links = [r.casefold() for r in links]
        else:
            start, links = parse(q, g.relations)
        if not start or not 1 <= len(links) <= 6 or not all(links):
            return HELP
        return g.follow(start, links) or "No complete path for these relations."
    if not re.search(
        r"\b(?:ticker|stock symbol|headquarters|headquartered|based|sector|industry|founding year|founded|birth country|country where|country of birth|airport country|country of airport|country containing airport|winner|winners|exchange|country was|companies|first nobel|nobel .+ first awarded|capital city|city is the capital|first .+ nobel|first (?:recipient|winner))\b",
        q,
        re.I,
    ):
        return
    g = builtin()
    for pattern, links in [
        (
            r"who (?:won|got|received) the first (nobel .+)",
            ["earliest edition", "winner"],
        ),
        (
            r"who was the first (?:winner|recipient) of the (nobel .+)",
            ["earliest edition", "winner"],
        ),
        (
            r"(?:when|what year|in what year) was (?:the )?(nobel .+) first awarded",
            ["earliest edition", "year"],
        ),
        (
            r"(?:of )?(?:which|what) country is (.+) the capital city(?: of)?",
            ["^capital"],
        ),
        (r"(.+) is the capital city of (?:what|which) country", ["^capital"]),
        (r"(?:what|which) city is the capital of (.+)", ["capital"]),
        (r"what is the capital city of (.+)", ["capital"]),
        (r"(?:which|what) country was (.+?) born in", ["birth country"]),
        (
            r"(?:which|what) (?:s&p 500 )?companies are headquartered in (.+)",
            ["^headquarters"],
        ),
        (
            r"(?:which|what) (?:s&p 500 )?companies are in (?:the )?(.+?) sector",
            ["^sector"],
        ),
        (
            r"(?:what is|which city is) the capital of the country where (.+) was born",
            ["birth country", "capital"],
        ),
        (
            r"(?:what|which) currency is used in the birth country of (.+)",
            ["birth country", "currency"],
        ),
        (
            r"(?:what|which) currency is used in the country of airport (.+)",
            ["airport country", "currency"],
        ),
        (r"where is (.+?) (?:headquartered|based)", ["headquarters"]),
        (r"when was (.+?) founded", ["founded"]),
        (
            r"(?:which|what) (?:company|business) (?:has|uses) (?:the )?(?:ticker|stock symbol)(?: symbol)? (.+)",
            ["^ticker"],
        ),
        (r"(?:what|which) sector is (.+) in", ["sector"]),
        (
            r"(?:what|which) exchange is (.+) (?:listed|traded) on",
            ["ticker", "exchange"],
        ),
    ]:
        if m := re.fullmatch(pattern, q, re.I):
            return g.query(m[1], links)
    start, links = parse(q, g.relations)
    return g.query(start, links)
