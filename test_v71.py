from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from assistant import Assistant
import roles71, arithmetic37


class UnitRoles(TestCase):
    def test_equations(self):
        for q, y in [
            (
                "Ava has 6 more marbles than Jo. Jo has 9 marbles. How many marbles does Ava have?",
                15,
            ),
            (
                "A store has 120 cups. It sold 30 cups and 40 cups. How many cups are left?",
                50,
            ),
            (
                "Tina bought 3 shirts for $15 each and a coat for $70. How much did she spend?",
                115,
            ),
            (
                "A class has 2 shelves with 12 red pencils and 5 blue pencils. How many pencils in total?",
                17,
            ),
        ]:
            with self.subTest(q=q):
                val, expr = roles71.infer(q)
                self.assertEqual(val, y)
                self.assertEqual(arithmetic37.calculate("answer=" + expr), val)

    def test_learned_fallback(self):
        with TemporaryDirectory() as folder:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(folder) / "db"
            )
            q = "A notebook costs 5 dollars. What is the price of 7 notebooks?"
            self.assertIsNone(roles71.infer(q))
            result = bot.ask("/school71 " + q, "s", "Local tools", "Default")[1]
            self.assertIn("Estimated answer: 35", result)
