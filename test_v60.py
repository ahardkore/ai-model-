from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from assistant import Assistant
from memory import history
import mobile20


class ReaderRouting(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "session.db"
        self.bot = Assistant(dict(profiles={"Default": ""}, index=False), self.db)
        self.q = "/extract The workshop moved to New York City in 2018. | Where did the workshop move?"

    def ask(self, text):
        return self.bot.ask(text, "s", "Local tools", "Default")

    def test_missing(self):
        with patch("mobile20.load", side_effect=FileNotFoundError):
            actual = self.ask(self.q)
            self.assertEqual(history(self.db, "s"), [(self.q, actual[1])])
            self.assertEqual(
                actual, self.ask(self.q.replace("/extract ", "/extract19 "))
            )

    def test_installed(self):
        try:
            mobile20.load()
        except (ImportError, FileNotFoundError):
            self.skipTest("Optional reader not installed")
        route, answer = self.ask(self.q)
        self.assertEqual(route, "MobileBERT QA")
        self.assertTrue(answer.startswith("New York City —"), answer)
        self.assertEqual(history(self.db, "s"), [(self.q, answer)])
