from compare89 import cases, normalize, Assistant, Path
from unittest.mock import patch
import json, sys, tempfile
from collections import Counter


def run(path, start, end):
    stats = Counter(total=0, estimated=0, exact=0, baseline=0, contained=0)
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for i, (q, a) in enumerate(cases(path)[start:end]):

            def ask(tag):
                return app.ask(q, tag + str(i), "Local tools", "Default")

            with patch("open99.answer", return_value=None):
                old = ask("old")[1]
            route, result = ask("new")
            pred = result.splitlines()[0]
            stats["total"] += 1
            stats["baseline"] += normalize(old.splitlines()[0]) == normalize(a)
            stats["exact"] += normalize(pred) == normalize(a)
            if route == "Reference estimate":
                stats["estimated"] += 1
                stats["contained"] += f" {normalize(a)} " in f" {normalize(pred)} "
    return dict(start=start, end=end, scores=stats)


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
