import tempfile, unittest
from pathlib import Path
from assistant import Assistant
import geo54


class LinkedTests(unittest.TestCase):
    def test_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(folder) / "bot.db"
            )

            def ask(q, session="a"):
                return bot.ask(q, session, "Local tools", "Default")

            self.assertIn(
                "Canada",
                ask("What currency is used in the country whose capital is Ottawa?")[1],
            )
            self.assertIn("French", ask("What languages are spoken there?")[1])
            self.assertIn("Ottawa", ask("What is its capital?")[1])
            self.assertNotEqual(ask("What is its capital?", "b")[0], "Linked geography")
            self.assertIn("Tokyo", ask("What is the capital of Japan?")[1])
            self.assertIn("JPY", ask("What currency is used there?")[1])
            ask("Hello")
            self.assertNotEqual(
                ask("What currency is used there?")[0], "Linked geography"
            )

    def test_unknown(self):
        self.assertIsNone(geo54.route("What currency is used there?"))
        self.assertIsNone(
            geo54.route(
                "What currency is used in the country whose capital is Atlantis?"
            )
        )
