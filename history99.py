"""Historical US executive office lookups from dated terms."""

import re, hashlib, json, sys, datetime
from pathlib import Path
from functools import lru_cache

FILE = Path(__file__).resolve().parent / "releases/v0.99-history/terms.json"


def build(file):
    import yaml

    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "a2ab6d1043f9fb77cffc6ffe97f87d774c7dbdd82bd22919b33e7dba7cba12df"
    ):
        raise ValueError("Unexpected source")
    data = {"prez": [], "viceprez": []}
    for person in yaml.safe_load(file.read_text()):
        n = person["name"]
        name = " ".join(n[k] for k in ("first", "middle", "last") if k in n)
        for term in person["terms"]:
            data[term["type"]].append([term["start"], term["end"], name, term["party"]])
    for role, terms in data.items():
        merged = []
        for a, b, name, party in sorted(terms):
            if merged and merged[-1][2] == name and merged[-1][1] == a:
                merged[-1][1] = b
                if merged[-1][3] != party:
                    merged[-1][3] += " → " + party
            else:
                merged.append([a, b, name, party])
        data[role] = merged
        print(role, len(merged))
    FILE.write_text(json.dumps(data))


@lru_cache(None)
def terms():
    return json.loads(FILE.read_text())


def answer(text):
    q = (
        text.strip()
        .casefold()
        .rstrip("?.")
        .replace("u.s.a.", "us")
        .replace("u.s.", "us")
    )
    m = re.fullmatch(
        r"who (?:was|is|served as) (?:the )?(?:(\d+)(?:st|nd|rd|th) )?(?:us |american )?(vice )?president(?: of (?:the )?(?:us|usa|united states(?: of america)?))?(?: (in|on) (.+))?",
        q,
    )
    if (
        not m
        or bool(m[1]) == bool(m[4])
        or not re.search(r"\b(us|usa|american|united states)\b", q)
    ):
        return
    rows = terms()["viceprez" if m[2] else "prez"]
    if m[1]:
        if len(m[1]) > 2 or not 1 <= int(m[1]) <= len(rows):
            return
        selected = [rows[int(m[1]) - 1]]
    elif m[3] == "in" and re.fullmatch("[0-9]{4}", m[4]) and "1789" <= m[4] <= "2025":
        selected = [r for r in rows if r[0][:4] <= m[4] <= r[1][:4]]
    else:
        for fmt in ("%Y-%m-%d", "%B %d, %Y", "%d %B %Y"):
            try:
                date = datetime.datetime.strptime(m[4], fmt).date().isoformat()
                break
            except ValueError:
                pass
        else:
            return
        if date > "2025-12-31":
            return
        selected = [r for r in rows if r[0] <= date < r[1]]
    if selected:
        return (
            "; ".join(dict.fromkeys(r[2] for r in selected))
            + "\n"
            + "\n".join(
                f'{name}: {a} – {b if b[:4]<="2025" else "ongoing as of 2025"} · {party}'
                for a, b, name, party in selected
            )
            + "\n[US Congress Legislators · executive terms]"
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
