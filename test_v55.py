import unittest, tempfile
from pathlib import Path
from assistant import Assistant
import bio55, bio29


class Biography(unittest.TestCase):
    def test_age(self):
        for end, expected in [
            ("2020-02-28", 19),
            ("2020-02-29", 20),
            ("2021-03-01", 21),
        ]:
            self.assertEqual(
                bio55.age(bio55.date("29 February 2000"), bio55.date(end)), expected
            )
        self.assertIsNone(bio55.date("1970"))

    def test_no_context(self):
        self.assertIsNone(bio55.route("When was she born?", []))
        self.assertIsNone(bio55.previous([("q", "other topic")]))

    @unittest.skipUnless(bio29.INDEX.exists(), "optional biography database")
    def test_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            bot = Assistant(
                dict(profiles={"Default": ""}, index=False), Path(folder) / "chat.db"
            )

            def ask(q):
                return bot.ask(q, "one", "Local tools", "Default")[1]

            self.assertIn("curie", ask("Who was Marie Curie?"))
            self.assertIn("1867", ask("When was she born?"))
            self.assertIn("42 years old", ask("How old was she on July 4, 1910?"))
            self.assertIn("66 years old", ask("How old was she when she died?"))
