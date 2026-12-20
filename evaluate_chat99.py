"""Real session import and chat. Score only the answer, never its evidence."""

from pathlib import Path
import sys, json, tempfile
from collections import Counter
from unittest.mock import patch
import quality99, books, train_adapt99 as train, train06, pilot_adapt99 as evidence_chat99
from assistant import Assistant


def run(file, start, count, mode):
    checks = Counter()
    scores = Counter()
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        path = folder / "chat.db"
        app = Assistant(
            dict(
                profiles=json.loads(Path("settings.json").read_text())["profiles"],
                index=False,
                packs_db=folder / "packs.db",
            ),
            path,
        )
        if mode == "history":
            cases = [(q, [ref], None) for q, ref, _ in quality99.facts(file)]
        else:
            rows, cases = train.dataset(file, False)
            book = folder / "Library.txt"
            book.write_text("\n\n".join(b for _, b in rows))
            books.learn(path, "test", book)
            checks["paragraphs"] = len(rows)
        assert len(cases[start : start + count]) == count
        original = evidence_chat99.rank
        for q, refs, body in cases[start : start + count]:
            selected = []

            def capture(question, rows):
                ranked = original(question, rows)
                selected.extend(ranked)
                if body:
                    checks["first_before"] += bool(rows and rows[0][-1] == body)
                    checks["first_after"] += bool(ranked and ranked[0][-1] == body)
                    checks["available"] += any(r[-1] == body for r in rows)
                return ranked

            with patch.dict(
                sys.modules, {"evidence_chat99": evidence_chat99}
            ), patch.object(evidence_chat99, "rank", side_effect=capture):
                route, text = app.ask(q, "test", "Local tools", "Evidence reader")
            scores["total"] += 1
            if route != "Evidence reader":
                continue
            answer, _, rest = text.partition("\nSuggested extract · ")
            quote = rest.split("\n“", 1)[1][:-1]
            assert answer in quote and any(quote in r[-1] for r in selected)
            em, f1 = max(train06.metrics(answer, a) for a in refs)
            scores["exact"] += em
            scores["f1_sum"] += f1
            scores["answered"] += 1
            if body:
                checks["source"] += quote in body
                checks["joint"] += em and quote in body
    return dict(mode=mode, start=start, scores=scores, checks=checks)


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]),
            indent=2,
        )
    )
