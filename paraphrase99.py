"""Fixed new phrasings; score by question and by path rather than duplicating examples."""

import json, tempfile, sys
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from assistant import Assistant
import books, planner99, train_plan99
from benchmark09 import tally

CASES = [
    ("currency", "What do travelers normally pay with in Japan?", "Japanese yen"),
    ("currency", "Visiting Oslo soon, which money do I take along?", "Norwegian krone"),
    (
        "currency",
        "If I arrive at airport LHR, which local currency should I carry?",
        "British pound",
    ),
    (
        "currency code",
        "Tell me the ISO currency code for the place served by JFK airport.",
        "USD",
    ),
    (
        "currency",
        "What currency do people use where Marie Curie was born?",
        "Polish złoty",
    ),
    (
        "currency code",
        "I need the currency code for the homeland of the winner of the 1921 Nobel Prize in Physics.",
        "EUR",
    ),
    (
        "capital",
        "Which city functions as the national capital in the country containing airport CDG?",
        "Paris",
    ),
    (
        "capital",
        "Name the capital of the nation in which Pierre Curie was born.",
        "Paris",
    ),
    ("country", "Where in the world is LHR airport, country wise?", "United Kingdom"),
    ("language", "In Brazil what language would locals speak to me?", "Portuguese"),
    (
        "language",
        "Which official language is spoken in the country that houses airport NRT?",
        "Japanese",
    ),
    ("region", "To which global region does Norway belong?", "Europe"),
    ("company", "Name the business behind the stock symbol NVDA.", "Nvidia"),
    ("exchange", "Which stock exchange handles shares of Tesla?", "Nasdaq"),
    (
        "headquarters",
        "In what city are the main corporate offices of Microsoft?",
        "Redmond, Washington",
    ),
    (
        "headquarters",
        "Where can I find the corporate home base of AAPL?",
        "Cupertino, California",
    ),
    ("ticker", "What trading symbol should I look up for Nvidia?", "NVDA"),
    ("industry", "Which industry best describes MSFT?", "Systems Software"),
    (
        "sector",
        "What is the broader GICS sector that includes Apple?",
        "Information Technology",
    ),
    ("founded", "In which year did Microsoft come into existence?", "1975"),
    (
        "winner",
        "Name the person who took home the 1921 Nobel Prize in Physics.",
        "Albert Einstein",
    ),
    (
        "award",
        "Which Nobel award went to Albert Einstein over his lifetime?",
        "1921 Nobel Prize in Physics",
    ),
]
BOOKS = [
    ("Who is credited with inventing the River Lens?", "Olive"),
    ("Who handled the design of River Lens?", "Kofi"),
    ("Which resource is required for River Lens?", "quartz"),
    ("What year did the invention of River Lens occur?", "1992"),
    ("What did Olive invent?", "River Lens"),
    ("Which organization did Olive establish?", "Azure Works"),
    ("Which city hosts the company that Olive founded?", "Lisbon"),
    ("Where is the firm created by the inventor of River Lens located?", "Lisbon"),
    ("Where is the institute founded by the designer of River Lens?", "Lima"),
    ("Who founded Azure Works?", "Olive"),
]


def run(folder):
    trained = {q for q, _ in train_plan99.examples(folder)}
    out = {}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=root / "packs"),
            root / "db",
        )
        for semantic in (False, True):
            stats = out["semantic" if semantic else "lexical"] = Counter()
            planner = planner99.answer
            for i, (goal, q, ref) in enumerate(CASES):
                match = planner99.locate(q)
                if match:
                    assert match[-1] not in trained, q

                def ask(tag):
                    return (
                        app.ask(
                            q, str(semantic) + tag + str(i), "Local tools", "Default"
                        )[1].split("\n")[0]
                        == ref
                    )

                with patch("planner99.answer", return_value=None):
                    base = ask("base")
                with patch(
                    "planner99.answer", side_effect=lambda text: planner(text, semantic)
                ):
                    current = ask("now")
                hit = planner99.suggest(q, semantic)
                stats["goal_top1"] += bool(hit and hit[2] == goal)
                tally(stats, base, current)
        f = root / "Notes.txt"
        f.write_text(
            "Olive invented River Lens in 1992. Olive founded Azure Works. Azure Works is located in Lisbon. Kofi designed River Lens. Kofi founded Mint Institute. Mint Institute is located in Lima. River Lens uses quartz."
        )
        books.learn(root / "db", "book", f)
        out["books"] = Counter()
        for q, ref in BOOKS:
            _, text = app.ask("/plan books " + q, "book", "Local tools", "Default")
            stats = out["books"]
            stats["total"] += 1
            stats["exact"] += text.split("\n")[0] == ref
            stats["cited"] += "Notes.txt #" in text
    return out


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
