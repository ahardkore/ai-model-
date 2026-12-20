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

                with patch("bio99.answer", return_value=None):
                    old = ask("old")[1]
                route, new = ask("new")
                c["before"] += old.splitlines()[0] == ref
                c["after"] += new.splitlines()[0] == ref
                c["biography"] += route == "Biography"
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
