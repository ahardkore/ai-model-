from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from assistant import Assistant
import math68, program10


class SchoolMath(TestCase):
    def test_model(self):
        with TemporaryDirectory() as d:
            bot = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
            for q, y in [
                (
                    "Anna needs 60 beads for a necklace. She already has 14. How many more beads does she need?",
                    46,
                ),
                ("Each notebook costs 5 dollars. How much will 7 notebooks cost?", 35),
                (
                    "The store had 17 red shirts and 8 blue shirts. How many shirts were there in all?",
                    25,
                ),
            ]:
                self.assertIsNone(program10.solve(q))
                answer = bot.ask("/school " + q, "s", "Local tools", "Default")[1]
                self.assertTrue(answer.startswith(f"Estimated answer: {y} ·"), answer)

    def test_binding(self):
        value, _ = math68.execute(
            "/ - number1 number0 number2", [Fraction(2), Fraction(7), Fraction(3)]
        )
        self.assertEqual(value, Fraction(5, 3))
