from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from assistant import Assistant
from memory import history


class ConversationTests(TestCase):
    def test_topic(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "chat.db"
            app = Assistant(dict(profiles={"Default": ""}, index=False), path)

            def ask(q):
                return app.ask(q, "a", "Local tools", "Default")[1]

            history(path, "a", append=("Where is the solar battery?", "Workshop rack"))
            for i in range(9):
                history(path, "a", append=(f"Cookbook {i}", "Soup"))
            before = history(path, "a")
            self.assertIn(
                "Workshop rack", ask("What did we discuss about the solar battery?")
            )
            self.assertIn("couldn’t find", ask("Do you remember alpine glaciers?"))
            with patch("semantic41.embed", side_effect=ImportError):
                self.assertIn("Workshop rack", ask("Remind me about solar battery."))
            self.assertEqual(before, history(path, "a"))
            history(path, "a", clear=True)
            self.assertIn("couldn’t find", ask("What did I say about solar battery?"))
