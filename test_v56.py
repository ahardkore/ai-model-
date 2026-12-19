import unittest, tempfile
from pathlib import Path
from assistant import Assistant
from memory import history
import working56 as w


class WorkingTests(unittest.TestCase):
    def test_context(self):
        self.assertIsNone(w.route("Double it", [("q", "10 kg")]))
        self.assertIsNone(w.route("Double it", [("q", "no"), ("q", "3")]))
        self.assertEqual(
            w.route("Double my last result", [("q", "no"), ("q", "3")])[1].splitlines()[
                0
            ],
            "6",
        )
        self.assertIn("undefined", w.route("Divide it by 0", [("q", "3")])[1])

    def test_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "chat.db"
            config = dict(profiles={"Default": ""}, index=False)

            def ask(q, s="a"):
                return Assistant(config, path).ask(q, s, "Local tools", "Default")[1]

            self.assertIn("Tokyo", ask("What is the capital of Japan?"))
            self.assertEqual(ask("/math 1/3"), "1/3")
            self.assertTrue(ask("Double it").startswith("2/3\n"))
            self.assertIn(
                "JPY", ask("Back to the country: What currency is used there?")
            )
            self.assertTrue(
                ask("Back to the calculation: increase it by 50%").startswith("1\n")
            )
            self.assertNotIn("Calculation:", ask("Double it", "b"))
            history(path, "a", clear=True)
            self.assertNotIn("Calculation:", ask("Double my last result"))

    def test_return_person(self):
        import bio29

        if not bio29.INDEX.exists():
            self.skipTest("Optional WikiBio index")
        with tempfile.TemporaryDirectory() as folder:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(folder) / "db"
            )

            def ask(q):
                return bot.ask(q, "a", "Local tools", "Default")[1]

            ask("Who was Marie Curie?")
            ask("What is the capital of Canada?")
            self.assertIn("1867", ask("Back to the person: When was she born?"))
