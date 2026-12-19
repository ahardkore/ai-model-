import unittest, tempfile
from pathlib import Path
import route53
from assistant import Assistant


class Natural(unittest.TestCase):
    def test_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(tmp) / "chat.db"
            )
            cases = [
                ("What is the capital of 日本?", "Geography", "Tokyo"),
                (
                    "A is larger than B. B is larger than C. Is A larger than C?",
                    "Structured logic",
                    "yes",
                ),
                (
                    "Mira went to the office. Mira took the pen. Where is the pen?",
                    "Location tracker",
                    "office",
                ),
                ("4 + 3*x = 25", "Linear equation", "x = 7"),
                (
                    "Which has a higher population? | East :: Population of 200 | West :: Population of 300",
                    "Document comparison",
                    "West",
                ),
            ]
            for i, (q, label, value) in enumerate(cases):
                with self.subTest(q=q):
                    route, answer = bot.ask(q, str(i), "Local tools", "Default")
                    self.assertEqual(route, label)
                    self.assertIn(value, answer)

    def test_pass(self):
        for q in [
            "/geo Japan",
            "What is capital investment?",
            "Write a poem",
            "Where is the pen?",
            "Tell me about Japan",
            "2+2=4",
        ]:
            self.assertIsNone(route53.route(q))
