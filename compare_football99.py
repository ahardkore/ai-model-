import tarfile, json, hashlib, tempfile, re, sys
from collections import defaultdict, Counter
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant


def run(file):
    assert (
        hashlib.sha256(file.read_bytes()).hexdigest()
        == "c27eadf7628186ac4734ec6494ca6cd261ff68e4aa43f11a778e42f40992b133"
    )
    groups = defaultdict(list)
    with tarfile.open(file) as tar:
        for obj in tar:
            if not re.search(r"/\d{4}/worldcup.json$", obj.name):
                continue
            year = obj.name.split("/")[-2]
            if year > "2022":
                continue
            for game in json.load(tar.extractfile(obj))["matches"]:
                if game.get("status") == "canceled":
                    continue
                a, b = game["team1"], game["team2"]
                s = game["score"]
                u, v = s if isinstance(s, list) else s.get("p", s.get("et", s["ft"]))
                x, y = sorted((a, b))
                q = f"Who won {x} vs {y} at the {year} World Cup?"
                groups[q].append(a if u > v else b if v > u else "Draw")
    c = Counter(
        matches=sum(map(len, groups.values())), questions=len(groups), before=0, after=0
    )
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for i, (q, refs) in enumerate(groups.items()):

            def ask(tag):
                return app.ask(q, tag + str(i), "Local tools", "Default")[
                    1
                ].splitlines()

            with patch("football99.answer", return_value=None):
                old = ask("old")
            new = ask("new")
            for key, output in [("before", old), ("after", new)]:
                values = (
                    output[:-1:2] if output[-1].startswith("[Fjelstul") else output[:1]
                )
                c[key] += values == refs
    return c


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
