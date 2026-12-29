"""Candidate generation and comparison across typed edges and title-matched prose."""

import re, sqlite3
from contextlib import closing
from pathlib import Path
from functools import lru_cache
from collections import Counter
from typing import NamedTuple
import numpy as np
import travel99, geo32, scale99, semantic41, mobile20, planner99

MODEL = Path(__file__).with_name("models") / "Grove-Scale-v0.99.npz"
SOURCES = [Path(__file__).with_name(n + ".db") for n in ("reference97", "dbpedia99")]
FIELDS = {
    "person": [
        "birth place",
        "birth date",
        "death date",
        "description",
        "birth country",
    ],
    "city": ["population", "time zone", "state", "latitude", "longitude", "country"],
}
PROMPTS = {
    "population": "how many people live in entity",
    "state": "which US state is entity in",
    "country": "what country is entity in",
    "birth country": "which country was entity born in",
    "birth place": "where was entity born",
    "birth date": "when was entity born",
    "death date": "when did entity die",
    "description": "who is entity",
    "time zone": "which time zone is entity in",
    "latitude": "what is the latitude of entity",
    "longitude": "what is the longitude of entity",
    "capital": "what is the capital of the country containing entity",
    "currency": "which currency is used in the country where entity is located",
    "currency code": "what is the currency code of the country containing entity",
    "language": "which language is spoken in the country where entity is located",
}


class Candidate(NamedTuple):
    value: str
    rel: str
    proof: str
    score: float = 0


def locate(db, q):
    if not 5 <= len(q) <= 200 or q.startswith("/") or "\n" in q:
        return
    clean = re.sub(r"['’]s\b", "", q.strip().rstrip("?!."), flags=re.I)
    words = clean.split()
    if len(words) > 25:
        return
    # Query all contiguous aliases with one indexed lookup, longest first.
    spans = {}
    for i in range(len(words)):
        for j in range(i + 1, min(i + 6, len(words)) + 1):
            raw = " ".join(words[i:j])
            key = geo32.key(raw)
            if len(key) < 3 or key in (
                "what",
                "which",
                "who",
                "why",
                "when",
                "where",
                "how",
                "the",
                "does",
                "was",
                "from",
                "and",
                "city",
                "state",
                "country",
                "name",
                "language",
                "born",
                "time",
                "did",
                "used",
                "are",
                "live",
                "people",
                "population",
                "latitude",
                "longitude",
                "birth",
                "death",
                "currency",
                "capital",
                "year",
                "money",
                "zone",
                "where was",
                "how many",
                "most",
                "which country",
                "old",
                "die",
            ):
                continue
            if geo32.key(words[i]) and words[i].lower() != "the":
                spans[key] = (i, j, raw)
    if not spans:
        return
    keys = db.execute(
        "SELECT DISTINCT name FROM nodes WHERE name IN ("
        + ",".join("?" * len(spans))
        + ")",
        tuple(spans),
    )
    found = sorted(
        (spans[k] for k, in keys), key=lambda x: (not x[2].endswith(","), x[0] - x[1])
    )
    if not found:
        return
    i, j, name = found[0]
    if (
        len(found) > 1
        and found[1][1] - found[1][0] == j - i
        and "," not in words[j - 1]
    ):
        return
    if words[j - 1].endswith(",") and j < len(words):
        for k in range(min(len(words), j + 3), j, -1):
            candidate = " ".join(words[i:k])
            if scale99.resolve(db, candidate):
                name = candidate
                j = k
                break
    ids = scale99.resolve(db, name)
    # Do not treat arbitrary one-word names as people. Homonyms need qualification.
    ids = [n for n in ids if n.startswith("geo:") or (n.startswith("Q") and j - i >= 2)]
    if len(ids) != 1:
        return
    ident = ids[0]
    kind = "person" if ident.startswith("Q") else "city"
    label = db.execute("SELECT label FROM nodes WHERE id=?", (ident,)).fetchone()[0]
    masked = geo32.key(" ".join(words[:i] + ["entity"] + words[j:]))
    if not masked or masked == "entity":
        return
    return ident, kind, label, masked


def prose(name):
    words = re.findall(r"\w+", name)
    if not words:
        return
    for path in SOURCES:
        if not path.is_file():
            continue
        with closing(
            sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            for t, b, s in db.execute(
                "SELECT title,body,source FROM passages WHERE passages MATCH ? LIMIT 24",
                ('title:"' + " ".join(words) + '"',),
            ):
                if geo32.key(str(t)) == geo32.key(name) and not s.startswith("WordNet"):
                    return b[:1200], s


@lru_cache(1)
def homonyms():
    return {geo32.key(n) for n in travel99.states().values()} | {
        geo32.key(lang) for c in geo32.atlas()[0].values() for lang in c["languages"]
    }


def candidates(db, q, reader=True, *, direct=False):
    hit = locate(db, q)
    if not hit:
        return
    ident, kind, name, masked = hit
    paths = [[r] for r in FIELDS[kind]] + [
        [FIELDS[kind][-1], r]
        for r in ("capital", "currency", "currency code", "language")
    ]
    # A named field has only one valid path. Skip both neural models here;
    # the trainer still requests all alternatives for contrastive examples.
    goal = intent(masked, kind) if direct else None
    if direct:
        words = set(masked.split())
        if words & {
            "before",
            "after",
            "next",
            "largest",
            "least",
            "more",
            "most",
            "than",
            "not",
            "and",
            "or",
            "between",
        } or re.search(r"\b(?:1[0-9]{3}|20[0-9]{2})\b", masked):
            return
        if kind == "city":
            # A country, state or language can also name a small town abroad.
            # Never silently project that town's facts onto the larger entity.
            if "," not in q and (geo32.resolve(name) or geo32.key(name) in homonyms()):
                return
            if (
                goal
                and goal in ("state", "country")
                and not re.fullmatch(
                    r"(?:(?:what|which|in what|in which) (?:us )?(?:state|country|nation) (?:is |contains |does )?(?:the city of )?entity(?: (?:located|found|belong|lie|sit|situated))?(?: in| to)?|(?:state|country|nation) (?:of |containing )?entity)",
                    masked,
                )
            ):
                return
            if goal in (
                "currency",
                "currency code",
                "language",
                "capital",
            ) and not re.search(
                r"\b(?:in|of|at|near|for|where) (?:the (?:city|country) of )?entity\b",
                masked,
            ):
                return
        if goal in ("death date", "birth date") and words & {
            "where",
            "why",
            "how",
            "who",
            "age",
            "old",
        }:
            return
    if goal:
        reader = False
        paths = [steps for steps in paths if steps[-1] == goal]
    options = []
    for steps in paths:
        text = scale99.follow(db, ident, steps)
        if text and "\n" in text and not text.startswith("Multiple records:"):
            v, proof = text.split("\n", 1)
            options.append(Candidate(v, steps[-1], proof))
    if reader and kind == "person" and (body := prose(name)):
        try:
            score, value, quote = mobile20.load().scored(body[0], q)
            if value and value in quote:
                options.append(
                    Candidate(
                        value, "excerpt", f"{name} · {body[1]}\n“{quote}”", float(score)
                    )
                )
        except (FileNotFoundError, ImportError):
            pass
    if options:
        return masked, kind, options


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def prototype(text):
    return {
        w
        for w in geo32.key(text).split()
        if w
        not in {
            "entity",
            "the",
            "of",
            "is",
            "was",
            "a",
            "in",
            "to",
            "did",
            "and",
            "does",
            "do",
            "it",
        }
    }


def intent(masked, kind):
    # Condition relation semantics on entity type, not just surface similarity.
    w = set(masked.split())
    person = kind == "person"
    if w & {
        "before",
        "after",
        "neighboring",
        "next",
        "border",
        "largest",
        "first",
        "second",
        "near",
        "east",
        "west",
        "north",
        "south",
        "previous",
        "between",
        "other",
        "currently",
    }:
        return
    if "capital" in w:
        return "capital"
    if w & {"money", "currency", "cash"}:
        return "currency code" if "code" in w else "currency"
    if w & {"language", "languages", "spoken", "speak"}:
        return "language"
    if person:
        if w & {"birth", "born", "birthplace", "birthday", "birthdate"}:
            if w & {"nation", "country"}:
                return "birth country"
            if w & {"city", "town", "where", "place", "birthplace"}:
                return "birth place"
            if w & {"day", "when", "year", "date", "birthdate", "birthday"}:
                return "birth date"
        if w & {"death", "die", "died", "pass"} and w & {"when", "year", "date"}:
            return "death date"
        if re.fullmatch(r"(who (is|was)|tell me about) entity", masked):
            return "description"
        if re.fullmatch(r"where (is|was) entity (originally )?from", masked):
            return "birth place"
    else:
        for key in ("latitude", "longitude", "population", "state", "country"):
            if key in w:
                return key
        if "timezone" in w or {"time", "zone"} <= w:
            return "time zone"
        if w & {"inhabitants", "residents", "populace"} or (
            "how many people" in masked and "live" in w
        ):
            return "population"
        if "nation" in w:
            return "country"


def features(masked, kind, options, sims):
    words = prototype(masked)
    values = Counter(geo32.key(o.value) for o in options)
    rows = []
    peak = max(sims.values())
    goal = intent(masked, kind)
    for o in options:
        excerpt = o.rel == "excerpt"
        sim = sims.get(o.rel, 0)
        tokens = prototype(PROMPTS.get(o.rel, ""))
        overlap = len(tokens & words)
        name_tokens = set(o.rel.split())
        name_tokens.discard("birth")
        rows.append(
            [
                goal == o.rel,
                goal is not None,
                sim,
                sim - peak,
                peak,
                overlap / max(1, len(tokens | words)),
                overlap / max(len(tokens), 1),
                len(words & name_tokens),
                len(words),
                kind == "city",
                excerpt,
                o.score,
                values[geo32.key(o.value)] > 1,
                len(o.value.split()),
                bool(re.search("[0-9]", o.value)),
                o.rel in ("birth country", "birth place", "country", "state"),
                o.rel in ("capital", "language", "currency", "currency code"),
                masked.startswith("where "),
                masked.startswith("when "),
                masked.startswith("what "),
                masked.startswith("who "),
                "born" in words,
                "country" in words,
                "state" in words,
                "year" in words,
                "how many" in masked,
                "language" in words,
            ]
        )
    return np.asarray(rows, dtype="f")


def similarities(masked, m, semantic):
    if semantic:
        vector = semantic41.embed([masked])[0]
        matrix = m["dense"]
    else:
        vector = planner99.lexical(masked)
        matrix = m["lex"]
    return dict(zip(PROMPTS, matrix @ vector, strict=False))


def choose(hit, semantic=True):
    masked, kind, options = hit
    m = load()
    try:
        sims = similarities(masked, m, semantic)
    except (ImportError, FileNotFoundError):
        sims = similarities(masked, m, False)
    scores = features(masked, kind, options, sims) @ m["coef"] + m["bias"]
    i = int(scores.argmax())
    return options[i], float(scores[i])


@lru_cache(1)
def municipalities():
    from collections import defaultdict

    result = defaultdict(dict)
    for port in travel99.airports()[0].values():
        if port.municipality:
            result[geo32.key(port.municipality)].setdefault(port.country, port)
    return result


def local_code(db, q):
    # Only country-level facts can be inferred from several namesakes with
    # the same country. Never infer a population or coordinates this way.
    match = re.fullmatch(
        r"(?:(?:what|which) (?:is the )?)?(?:iso )?currency code (?:is used in|in|for|of) (.{2,65})",
        q.strip().rstrip("?."),
        re.I,
    )
    if not match:
        return
    name = match[1]
    key = geo32.key(name)
    if not key or geo32.resolve(name) or key in homonyms() or "," in name:
        return
    cities = travel99.city_candidates(name)
    ports = municipalities().get(key, {})
    codes = {c.country for c in cities} | set(ports)
    alias_count = 0
    if (
        not codes
        and db.execute("SELECT 1 FROM sqlite_master WHERE name='aliases'").fetchone()
    ):
        for (target,) in db.execute(
            "SELECT target FROM aliases a JOIN edges e ON e.subject=a.subject WHERE a.name=? AND e.relation='country'",
            (key,),
        ):
            codes.add(target.removeprefix("iso:"))
            alias_count += 1
    if len(codes) != 1:
        return
    country = codes.pop()
    text = scale99.follow(db, "iso:" + country, ["currency code"])
    if not text or "\n" not in text:
        return
    value, proof = text.split("\n", 1)
    if alias_count:
        source = f"{travel99.GEO} · {alias_count} matching alternate names"
    elif cities:
        source = f"{travel99.GEO} · {len(cities)} matching places"
    else:
        port = ports[country]
        source = f"{travel99.AIR} · municipality for {port.code}"
    return (
        f"{value}\n{name} → country → {travel99.country(country)} [{source}]\n{proof}"
    )


def answer(q, semantic=True):
    if not scale99.INDEX.is_file():
        return
    with scale99.connect(scale99.INDEX) as db:
        hit = candidates(db, q, direct=True)
        if not hit:
            return local_code(db, q)
    masked, kind, options = hit
    goal = intent(masked, kind)
    if goal:
        picked = options[0]
        if (
            kind == "person"
            and goal in ("currency", "capital", "currency code", "language")
            and not {"birth", "born", "birthplace"} & set(masked.split())
        ):
            return
        if (
            kind == "city"
            and goal
            in ("capital", "currency", "currency code", "language", "country", "state")
            and re.search(
                r"\b(?:who|when|how|born|why|president|played|team|won|did|founded|located directly)\b",
                masked,
            )
        ):
            return
    else:
        if not any(o.rel == "excerpt" for o in options):
            return
        picked, score = choose(hit, semantic)
        if picked.rel != "excerpt" or score < 0:
            return
    value = picked.value
    if picked.rel in ("birth date", "death date") and "year" in masked.split():
        value = value[:4]
    return value + "\n" + picked.proof
