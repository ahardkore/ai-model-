import csv, datetime, hashlib, json, sys, tempfile
from unittest.mock import patch
from pathlib import Path
from collections import Counter
from assistant import Assistant


def run(file):
    assert (
        hashlib.sha256(file.read_bytes()).hexdigest()
        == "4a82ce9250e0f7fea1fa1df63f8bf793b053f61e13acc7536b66f65342af616a"
    )
    people = {
        r["laureate_id"]: r
        for r in csv.DictReader(file.open())
        if r["laureate_type"] == "Individual"
    }
    scores = {}
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for field, template in [
            ("birth_date", "When was {} born?"),
            ("death_date", "When did {} die?"),
        ]:
            c = scores[field] = Counter(total=0, before=0, after=0, biography=0)
            for key, r in people.items():
                try:
                    ref = (
                        datetime.date.fromisoformat(r[field])
                        .strftime("%B %d, %Y")
                        .replace(" 0", " ")
                    )
                except ValueError:
                    continue
                q = template.format(r["full_name"])
                c["total"] += 1

                def ask(tag):
                    return app.ask(q, field + key + tag, "Local tools", "Default")

                with patch("prizes99.answer", side_effect=__import__("bio99").answer):
                    old = ask("old")[1]
                route, new = ask("new")
                c["before"] += old.splitlines()[0] == ref
                c["after"] += new.splitlines()[0] == ref
                c["biography"] += route == "Biography"
        from collections import defaultdict

        groups = defaultdict(set)
        winners = defaultdict(set)
        with file.open() as stream:
            for row in csv.DictReader(stream):
                year, cat, name = row["prize_year"], row["category"], row["full_name"]
                groups[year, cat].add(name)
                winners[name].add(year)
        for task, questions in [
            (
                "recipients",
                [
                    (f"Who won the Nobel Prize in {cat} in {year}?", refs)
                    for (year, cat), refs in groups.items()
                ],
            ),
            (
                "years",
                [
                    (f"When did {name} win the Nobel Prize?", refs)
                    for name, refs in winners.items()
                ],
            ),
        ]:
            c = scores[task] = Counter(total=0, before=0, after=0, answered=0)
            for i, (q, refs) in enumerate(questions):
                c["total"] += 1
                for tag in ["before", "after"]:
                    with patch(
                        "prizes99.answer",
                        side_effect=(
                            __import__("bio99").answer
                            if tag == "before"
                            else __import__("prizes99").answer
                        ),
                    ):
                        route, result = app.ask(
                            q, task + str(i) + tag, "Local tools", "Default"
                        )
                    c[tag] += set(result.splitlines()[0].split("; ")) == refs
                    c["answered"] += tag == "after" and route == "Biography"
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
