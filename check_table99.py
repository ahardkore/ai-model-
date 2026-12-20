"""End-to-end calculation smoke test against independently computed CSV aggregates."""

import random, sys, json, csv, sqlite3
from collections import Counter
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
from assistant import Assistant
import books


def run():
    rng = random.Random(99)
    scores = Counter()
    with TemporaryDirectory() as tmp, closing(sqlite3.connect(":memory:")) as db:
        path = Path(tmp) / "db"
        app = Assistant(dict(profiles={"Default": ""}, index=False), path)
        db.execute("create table sales(region text,profit integer)")
        for n in range(1, 51):
            rows = [
                (rng.choice(["East", "West"]), rng.randint(-10000, 10000))
                for _ in range(80)
            ]
            file = Path(tmp) / f"Sales{n}.csv"
            with file.open("w") as stream:
                w = csv.writer(stream)
                w.writerow(["Region", "Profit"])
                w.writerows(rows)
            books.learn(path, "tables", file)
            db.execute("delete from sales")
            db.executemany("insert into sales values (?,?)", rows)
            for region in ("East", "West"):
                expected = db.execute(
                    "select count(*),sum(profit),avg(profit),min(profit),max(profit) from sales where region=?",
                    (region,),
                ).fetchone()
                for query, ref in zip(
                    (
                        "count rows",
                        "sum Profit",
                        "average Profit",
                        "min Profit",
                        "max Profit",
                    ),
                    expected,
                ):
                    answer = app.ask(
                        f"/table {n} {query} where Region = {region}",
                        "tables",
                        "Local tools",
                        "Default",
                    )[1]
                    scores["total"] += 1
                    scores["correct"] += float(answer.splitlines()[0]) == ref
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
