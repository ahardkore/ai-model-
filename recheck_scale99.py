"""Recheck changed routes only after narrowing city interpretations. Subset by construction."""

from collections import Counter
import importlib.machinery, json, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from assistant import Assistant
from validate_scale99 import cases, grade
import rank_scale99 as new, scale99


def run(folder, split, pilot):
    old = importlib.machinery.SourceFileLoader("pilot_scale", str(pilot)).load_module()
    old.MODEL = new.MODEL
    old.SOURCES = new.SOURCES
    stats = Counter()
    with tempfile.TemporaryDirectory() as d, scale99.connect() as db:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for i, (q, refs) in enumerate(cases(folder, split)):
            hit = old.locate(db, q)
            if not hit:
                continue
            _, kind, _, masked = hit
            if kind == "city" and not old.intent(masked, kind):
                continue
            # Only a removed candidate group can change the answer. No new values.
            if new.candidates(db, q, reader=False, direct=True):
                continue
            if kind == "city" and not old.candidates(db, q, reader=False, direct=True):
                continue
            with patch("rank_scale99.answer", side_effect=old.answer):
                was, a = app.ask(q, "pilot" + str(i), "Local tools", "Default")
            if was != "Local atlas":
                continue
            now, b = app.ask(q, "new" + str(i), "Local tools", "Default")
            if a != b:
                stats["removed"] += 1
                stats["removed_correct"] += grade(a, refs)[0]
                stats["fallback_correct"] += grade(b, refs)[0]
    print(json.dumps(dict(split=split, changes=stats), indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
