"""Seeded mixed-topic conversations, using actual Assistant dispatch and storage."""

from pathlib import Path
from tempfile import TemporaryDirectory
from fractions import Fraction
from collections import Counter
import json, random
from assistant import Assistant
from memory import history


def run():
    rng = random.Random(56)
    counts = Counter()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "chat.db"
        bot = Assistant(dict(profiles={"Default": ""}, index=False), path)
        for n in range(30):
            session = str(n)
            a = rng.randint(-100, 100)
            b = rng.randint(1, 19)
            c = rng.randint(1, 30)
            p = rng.randint(1, 99)
            country, city, currency = rng.choice(
                [
                    ("Canada", "Ottawa", "CAD"),
                    ("Japan", "Tokyo", "JPY"),
                    ("France", "Paris", "EUR"),
                ]
            )
            x = Fraction(a, b)

            def ask(q):
                return bot.ask(q, session, "Local tools", "Default")[1]

            def check(q, expected):
                return ask(q).splitlines()[0] == str(expected)

            ok = [
                city in ask("What is the capital of " + country + "?"),
                check(f"/math {a}/{b}", x),
                check(f"Add {c} to that result", x + c),
                currency in ask("Back to the country: what currency is used there?"),
            ]
            x = (x + c) * Fraction(100 - p, 100)
            ok.extend(
                [
                    check(f"Decrease my last result by {p}%", x),
                    check("Now halve it", x / 2),
                    check(f"Multiply that by {b}", x * b / 2),
                ]
            )
            counts["turns"] += len(ok)
            counts["correct"] += sum(ok)
            counts["conversations"] += 1
            counts["complete"] += all(ok)
            for i, v in enumerate(ok, 1):
                counts[f"turn_{i}"] += v
    return counts


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
