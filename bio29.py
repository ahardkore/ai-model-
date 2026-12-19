"""Read-only lookup over the 2015 WikiBio training snapshot."""

from pathlib import Path
from contextlib import closing
import json, re, sqlite3, unicodedata

INDEX = Path(__file__).resolve().parent / "bio29.db"


def key(s):
    text = "".join(
        c
        for c in unicodedata.normalize("NFD", s.casefold())
        if not unicodedata.combining(c)
    )
    return " ".join(re.findall(r"\w+", text.replace("'", "").replace("’", "")))


PATTERNS = [
    (r"(?:when|what year|in what year) was (.+) born", "birth_date"),
    (r"where was (.+) born", "birth_place"),
    (r"(?:when|what year|in what year) did (.+) die", "death_date"),
    (r"where did (.+) die", "death_place"),
    (r"what (?:is|was) the birth name of (.+)", "birth_name"),
    (r"what nationality (?:is|was) (.+)", "nationality"),
    (r"who (?:is|was) (.+)", "summary"),
]


def lookup(q, path=INDEX, allow_title=False):
    if not path.is_file():
        return None
    text = key(q)
    for pattern, field in PATTERNS:
        m = re.fullmatch(pattern, text)
        if m:
            name = m[1]
            break
    else:
        if not allow_title:
            return None
        name = text
        field = "summary"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "select id,title,summary,fields from people where name=? limit 2", (name,)
        ).fetchall()
    if len(rows) != 1:
        return None
    num, title, summary, fields = rows[0]
    value = summary if field == "summary" else json.loads(fields).get(field)
    if not value and field == "birth_date":
        lead = re.search(r"\(([^()]{1,170})\)", summary[:300].casefold())
        if lead:
            dates = lead[1].split(";")[-1].strip().split(" -- ")
            first = dates[0].removeprefix("born ")
            months = "(?:january|february|march|april|may|june|july|august|september|october|november|december)"
            if (dates[0].startswith("born ") or len(dates) == 2) and re.fullmatch(
                rf"(?:\d{{1,2}} {months} |{months} \d{{1,2}}, )?\d{{4}}", first
            ):
                value = first
    if not value:
        return None
    if "year" in text.split()[:3] and field.endswith("_date"):
        dates = re.findall(r"\b\d{4}\b", value)
        if len(dates) != 1:
            return None
        value = dates[0]
    return (
        value,
        f'WikiBio · September 2015 · {title} · {field.replace("_"," ")} · https://en.wikipedia.org/?curid={num}',
    )


def respond(q):
    if not INDEX.is_file():
        return "Install the optional WikiBio index with python build29.py."
    hit = lookup(q, allow_title=True)
    return (
        "\n".join(hit)
        if hit
        else "No unique biography or matching field in the 2015 snapshot."
    )
