"""Score exact zone names separately from matching sampled clock offsets."""

from pathlib import Path
from datetime import datetime, timezone
from collections import Counter
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import tempfile, sys, json
from assistant import Assistant
import validate_travel99


def offsets(name):
    z = ZoneInfo(name)
    return [
        datetime(2026, m, 15, tzinfo=timezone.utc).astimezone(z).utcoffset()
        for m in range(1, 13)
    ]


def run(air, flights):
    report = []
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(index=False, packs_db=Path(d) / "packs", profiles={"Default": ""}),
            Path(d) / "chat",
        )
        tests = [
            (q, r)
            for k, q, r in validate_travel99.questions(air, flights, 2000)
            if k == "zone"
        ]
        for start in (0, 1000):
            stats = Counter()
            for i, (q, ref) in enumerate(tests[start : start + 1000]):
                route, text = app.ask(q, str(i + start), "Local tools", "Default")
                stats["total"] += 1
                if route != "Travel" or text.startswith("Which city?"):
                    continue
                value = text.splitlines()[0]
                stats["returned"] += 1
                stats["exact"] += value == ref
                proxy = "Estimated near" in text
                stats["proxy"] += proxy
                stats["proxy_exact"] += proxy and value == ref
                try:
                    stats["offsets"] += offsets(value) == offsets(ref)
                except (ZoneInfoNotFoundError, ValueError):
                    stats["missing_zone"] += 1
            report.append(dict(start=start, stats=stats))
    return report


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
