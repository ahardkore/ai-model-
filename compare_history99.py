import re, sys, json, hashlib, tempfile
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant


def run(file):
    assert (
        hashlib.sha256(file.read_bytes()).hexdigest()
        == "f948974b7bc61c051865f7877d99faa3506f4ce395e58864a154abb9d6bb6fb1"
    )
    records = re.findall(
        r'order: (\d+),\s+name: "([^"]+)".*?startYear: (\d+),\s+endYear: (\d+|null)',
        file.read_text(),
        re.S,
    )
    assert len(records) == 46

    def identity(name):
        parts = name.casefold().split()
        first = {"jimmy": "james", "bill": "william", "joe": "joseph"}.get(
            parts[0], parts[0]
        )
        return (
            first,
            parts[-1],
            parts[1][0] if parts[-1] in ("bush", "adams") and len(parts) > 2 else "",
        )

    tasks = {"ordinal": [], "year": []}
    for n, name, a, b in records:
        suffix = (
            "th"
            if n in ("11", "12", "13")
            else {"1": "st", "2": "nd", "3": "rd"}.get(n[-1], "th")
        )
        tasks["ordinal"].append((f"Who was the {n}{suffix} US president?", [name]))
    for year in range(1789, 2022):
        tasks["year"].append(
            (
                f"Who was president of the United States in {year}?",
                [
                    name
                    for _, name, a, b in records
                    if int(a) <= year <= int(b if b != "null" else "2021")
                ],
            )
        )
    scores = {}
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for task, items in tasks.items():
            c = scores[task] = dict(total=len(items), before=0, after=0, exact=0)
            for i, (q, refs) in enumerate(items):

                def ask(tag):
                    return (
                        app.ask(q, task + tag + str(i), "Local tools", "Default")[1]
                        .splitlines()[0]
                        .split("; ")
                    )

                with patch("history99.answer", return_value=None):
                    old = ask("old")
                new = ask("new")
                c["exact"] += new == refs
                for key, values in [("before", old), ("after", new)]:
                    c[key] += list(map(identity, values)) == list(map(identity, refs))
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
