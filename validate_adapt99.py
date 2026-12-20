"""Hold out whole source paragraphs from the pilot; use ordinary Assistant.ask."""

from pathlib import Path
import sys, json
from collections import Counter
from unittest.mock import patch
from benchmark09 import tally
from assistant import Assistant
import multiread99, train_adapt99, train06, compare_adapt99


def sample(cases, start, count):
    seen = {body for _, _, body in cases[:400]}
    out = []
    for item in cases[400:]:
        if item[-1] not in seen:
            out.append(item)
            seen.add(item[-1])
    if len(out) < start + count:
        raise ValueError("Insufficient disjoint paragraphs")
    return out[start : start + count]


def run(file, path, start, count, mode):
    _, cases = train_adapt99.dataset(file, False)
    stats = Counter()
    scores = Counter()
    app = Assistant(
        dict(
            profiles=json.loads(Path("settings.json").read_text())["profiles"],
            index=False,
            packs_db=path.parent / "packs",
        ),
        path,
    )
    read = multiread99.read
    for q, refs, body in sample(cases, start, count):
        current = []

        def capture(q, ranked):
            candidates = read(q, ranked)
            current.extend(candidates)
            return candidates

        text = f"Passage: {body}\nQuestion: {q}" if mode == "given" else q
        with patch("multiread99.read", side_effect=capture):
            route, result = app.ask(text, "test", "Local tools", "Evidence reader")
        base = compare_adapt99.grade(current[0][0], refs)[0] if current else 0
        answer = 0
        if route == "Evidence reader":
            value, _, rest = result.partition("\nSuggested extract · ")
            quote = rest.split("\n“", 1)[1][:-1]
            assert value in quote and (
                quote in body
                if mode == "given"
                else any(quote in c[0][-1][-1] for c in current)
            )
            answer, f1 = max(train06.metrics(value, r) for r in refs)
            if " · stronger match\n“" in rest:
                stats["strong"] += 1
                stats["strong_exact"] += answer
                stats["strong_source"] += quote in body
                stats["strong_joint"] += answer and quote in body
            stats["f1_sum"] += f1
            stats["answered"] += 1
            stats["source"] += quote in body
            stats["joint"] += answer and quote in body
        if mode == "given":
            scores["total"] += 1
            scores["new"] += answer
        else:
            tally(scores, base, answer)
    return dict(start=start, mode=mode, exact=scores, checks=stats)


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]),
                Path(sys.argv[2]),
                int(sys.argv[3]),
                int(sys.argv[4]),
                sys.argv[5],
            ),
            indent=2,
        )
    )
