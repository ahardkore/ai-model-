import random, sqlite3, sys, json, tempfile
from contextlib import closing
from collections import Counter, defaultdict
from unittest.mock import patch
from pathlib import Path
from assistant import Assistant


def run():
    rng = random.Random(990)
    scores = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as d, closing(sqlite3.connect(":memory:")) as db:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for i in range(200):
            y = (
                [1600, 1700, 1800, 1900, 2000, 2100, 2200, 2300, 2400][i]
                if i < 9
                else rng.randrange(1583, 2600)
            )
            a = f"{y}-{rng.randint(1,12):02}-{rng.randint(1,28):02}"
            n = rng.randrange(1, 3000)
            weekday, b, days, feb = db.execute(
                "select strftime('%w',?),date(?,?||' days'),julianday(date(?,?||' days'))-julianday(?),strftime('%d',date(?,'-1 day'))",
                (a, a, n, a, n, a, f"{y}-03-01"),
            ).fetchone()
            for task, q, ref in [
                (
                    "weekday",
                    f"What day of the week was {a}?",
                    "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()[
                        int(weekday)
                    ],
                ),
                (
                    "difference",
                    f"How many days between {a} and {b}?",
                    f"{int(days)} days",
                ),
                ("offset", f"What date is {n} days after {a}?", b),
                ("leap", f"Is {y} a leap year?", "Yes" if feb == "29" else "No"),
                ("month", f"How many days are in February {y}?", feb + " days"),
            ]:

                def ask(tag):
                    return app.ask(q, task + str(i) + tag, "Local tools", "Default")[
                        1
                    ].splitlines()[0]

                with patch("calendar99.answer", return_value=None):
                    old = ask("old")
                c = scores[task]
                c["total"] += 1
                c["before"] += old == ref
                c["after"] += ask("new") == ref
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
