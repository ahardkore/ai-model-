"""FIFA World Cup results, from the Fjelstul World Cup Database."""

import csv, json, re, hashlib, sys
from pathlib import Path
from functools import lru_cache

FILE = Path(__file__).resolve().parent / "releases/v0.99-football/games.json"


def build(file):
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "037f718764758e7dda3a2918276f85fa8389af1d50999d2a480c8a6a49408875"
    ):
        raise ValueError("Unexpected archive")
    data = {}
    with file.open() as stream:
        for r in csv.DictReader(stream):
            y = r["match_date"][:4]
            data.setdefault(y, []).append(
                [
                    r[key]
                    for key in (
                        "match_date",
                        "stage_name",
                        "home_team_name",
                        "away_team_name",
                        "home_team_score",
                        "away_team_score",
                        "home_team_score_penalties",
                        "away_team_score_penalties",
                        "city_name",
                        "country_name",
                    )
                ]
            )
    FILE.write_text(json.dumps(data, ensure_ascii=False))


@lru_cache(None)
def games():
    return json.loads(FILE.read_text())


def team(s):
    s = s.casefold()
    return {
        "usa": "united states",
        "ireland": "republic of ireland",
        "bosnia-herzegovina": "bosnia and herzegovina",
        "côte d'ivoire": "ivory coast",
        "us": "united states",
        "korea republic": "south korea",
        "ir iran": "iran",
        "germany fr": "west germany",
    }.get(s, s)


def answer(text):
    q = text.strip().casefold().rstrip("?.").replace("’", "'")
    if "world cup" not in q:
        return
    years = re.findall(r"\b\d{4}\b", q)
    if len(years) != 1 or years[0] not in games():
        return
    y = years[0]
    rows = games()[y]
    women = int(y) % 2 == 1
    if ("women's" in q and not women) or ("men's" in q.split() and women):
        return
    q = re.sub(r"(?:fifa )?(?:(?:wo)?men's )?world cup", "world cup", q)
    q = q.replace("world cup in " + y, y + " world cup")
    label = f"Fjelstul · {y} FIFA " + ("Women" if women else "Men") + "'s World Cup"
    if q in (
        f"who hosted the {y} world cup",
        f"where was the {y} world cup held",
        f"which country hosted the {y} world cup",
    ):
        return "; ".join(sorted({r[-1] for r in rows})) + f"\n[{label}]"
    m = re.fullmatch(
        r"(who won|what was the score (?:of|in)|where was) (?:the )?(.+)", q
    )
    if not m:
        return
    task, subject = m.groups()
    score = task.startswith("what")
    pair = None
    if subject in (y + " world cup", y + " world cup final", "world cup final in " + y):
        if y == "1950" and "final" in subject:
            return (
                "There was no single final in 1950. Uruguay won the final round.\n["
                + label
                + "]"
            )
        if "final" not in subject and task != "who won":
            return
        selected = [
            r
            for r in rows
            if r[1] == "final" or (y == "1950" and r[2:4] == ["Uruguay", "Brazil"])
        ]
    else:
        pair = re.fullmatch(
            r"(.+?) (?:vs\.?|versus|against) (.+?) (?:at|in) (?:the )?"
            + y
            + r" world cup",
            subject,
        )
        if not pair:
            return
        a, b = map(team, pair.groups())
        selected = [r for r in rows if {team(r[2]), team(r[3])} == {a, b}]
    output = []
    for date, stage, home, away, h, v, p, t, city, country in selected:
        if pair and team(home) != a:
            home, away, h, v, p, t = away, home, v, h, t, p
        left, right = (int(h), int(p)), (int(v), int(t))
        winner = home if left > right else away if right > left else "Draw"
        result = f"{h}–{v}" + (f" ({p}–{t} on penalties)" if int(p) + int(t) else "")
        value = (
            result
            if score
            else city + ", " + country if task == "where was" else winner
        )
        output.append(f"{value}\n{home} vs {away}: {result} · {stage}, {date}")
    if output:
        return "\n".join(output) + f"\n[{label}]"


if __name__ == "__main__":
    build(Path(sys.argv[1]))
