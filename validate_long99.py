"""Same-article contiguous passages. Do not show paragraph identities to the reader."""

from pathlib import Path
from collections import Counter, defaultdict
import json, sys, tempfile, time
import train_adapt99, validate_adapt99, train06, adapt99
from assistant import Assistant
from benchmark09 import tally


def run(file, start, count, width):
    rows, cases = train_adapt99.dataset(file, False)
    groups = defaultdict(list)
    index = {}
    for title, body in rows:
        index[body] = (title, len(groups[title]))
        groups[title].append(body)
    stats = Counter()
    exact = Counter()
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(
                profiles={"Evidence reader": ""},
                index=False,
                packs_db=Path(d) / "packs",
            ),
            Path(d) / "db",
        )
        for i, (q, refs, body) in enumerate(
            validate_adapt99.sample(cases, start, count)
        ):
            title, j = index[body]
            group = groups[title]
            pos = max(0, min(j - i % width, len(group) - width))
            text = "\n\n".join(group[pos : pos + width])
            assert body in text and len(text) <= 32768
            stats["characters"] += len(text)
            t = time.monotonic()
            hit = adapt99.select(
                adapt99.candidates(q, [("Pasted passage", "this message", text)])
            )
            stats["old_seconds"] += time.monotonic() - t
            old = hit[0] if hit else ""
            t = time.monotonic()
            route, result = app.ask(
                f"Passage: {text}\nQuestion: {q}",
                str(i),
                "Local tools",
                "Evidence reader",
            )
            stats["new_seconds"] += time.monotonic() - t
            new = ""
            if route == "Evidence reader":
                new, rest = result.split("\nSuggested extract · ", 1)
                quote = rest.split("\n“", 1)[1][:-1]
                assert new in quote and quote in text
                stats["answered"] += 1
                stats["source"] += quote in body
            a, f = max(train06.metrics(old, r) for r in refs)
            b, g = max(train06.metrics(new, r) for r in refs)
            tally(exact, a, b)
            stats["old_f1"] += f
            stats["new_f1"] += g
            stats["joint"] += bool(b and new and quote in body)
    return dict(start=start, width=width, exact=exact, stats=stats)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]), *map(int, sys.argv[2:])), indent=2))
