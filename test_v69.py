from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
import rank69, program10, arithmetic37
from assistant import Assistant


class Steps(TestCase):
    def test_multistep(self):
        q = "Mia buys 3 books for $5 each and 2 pens for $4 each. How much did she pay in total?"
        self.assertIsNone(program10.solve(q))
        value, expr = rank69.predict(q)
        self.assertEqual(value, 23)
        self.assertEqual(arithmetic37.calculate("answer=" + expr), value)
        with TemporaryDirectory() as tmp:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(tmp) / "chat.db"
            )
            answer = bot.ask("/steps69 " + q, "s", "Local tools", "Default")[1]
            self.assertIn("Estimated answer: 23", answer)
            self.assertIn(expr, answer)

    def test_explicit(self):
        self.assertEqual(
            rank69.predict(
                "A shop has 5 boxes of 6 pens. It sells 4 pens. How many remain?"
            )[0],
            26,
        )
        self.assertIsNone(rank69.predict("No amounts here."))
