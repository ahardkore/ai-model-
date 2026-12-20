"""Extract dated biographies from Wikipedia lead paragraphs."""

import re, json, sqlite3, datetime, functools
from pathlib import Path
from contextlib import closing

FILE = Path(__file__).resolve().parent / "releases/v0.99-bio/dates.json"
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE = rf"(?:\d{{1,2}} {MONTH} \d{{4}}|{MONTH} \d{{1,2}}, \d{{4}})"


def parse(body):
    for block in re.findall(r"\(([^()]{1,220})\)", body[:350]):
        m = re.search(rf"\b({DATE})\s*[–—-]\s*({DATE})$", block)
        if not m:
            m = re.search(rf"\bborn (?:[^;]*? )?({DATE})$", block)
        if m:
            try:
                dates = [
                    datetime.datetime.strptime(
                        x, "%d %B %Y" if x[0].isdigit() else "%B %d, %Y"
                    )
                    .date()
                    .isoformat()
                    for x in m.groups()
                ]
            except ValueError:
                continue
            if len(dates) == 1 or dates[0] < dates[1]:
                return dates


def build():
    found = {}
    for file in ["wiki16.db", "simple47.db"]:
        seen = set()
        with closing(sqlite3.connect(file)) as db:
            for title, body, source in db.execute(
                "select title,body,source from passages order by rowid"
            ):
                if source != "Wikipedia" and not source.startswith(
                    "https://simple.wikipedia.org/"
                ):
                    continue
                title = str(title).strip()
                key = title.casefold()
                if key in seen or " " not in key or "(" in key:
                    continue
                seen.add(key)
                dates = parse(body)
                if dates:
                    found.setdefault(key, []).append([title, source, dates])
    FILE.write_text(json.dumps(found, ensure_ascii=False, sort_keys=True))
    print(len(found))


@functools.lru_cache(None)
def index():
    return json.loads(FILE.read_text())


@functools.lru_cache(None)
def aliases():
    by_pair = {}
    for key in index():
        parts = key.split()
        if len(parts) >= 2:
            by_pair.setdefault((parts[0], parts[-1]), []).append(key)
    return by_pair


def resolve(key):
    if key in index():
        return index()[key]
    parts = key.split()
    if not 2 <= len(parts) <= 6:
        return []
    keys = aliases().get((parts[0], parts[-1]), [])
    if len(keys) != 1:
        return []
    other = keys[0].split()
    if min(len(parts), len(other)) != 2:
        return []
    return index()[keys[0]]


def answer(text):
    q = text.strip().rstrip("?.").casefold()
    m = re.fullmatch(
        r"(when|what year|in what year|on what date) (?:was (.+) born|did (.+) die)", q
    )
    if not m:
        return
    i = int(bool(m[3]))
    records = resolve(m[2] or m[3])
    hits = {
        dates[i]: (name, source) for name, source, dates in records if len(dates) > i
    }
    if len(hits) != 1:
        return
    date, (name, source) = hits.popitem()
    value = (
        date[:4]
        if "year" in m[1]
        else datetime.date.fromisoformat(date).strftime("%B %d, %Y").replace(" 0", " ")
    )
    if source.startswith("https:"):
        source = "Simple Wikipedia"
    label = "Possible match: " if name.casefold() != (m[2] or m[3]) else ""
    return f"{value}\n[{label}{name} · {source}]"


if __name__ == "__main__":
    build()
