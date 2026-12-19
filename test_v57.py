from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from memory import history
from assistant import Assistant
import workspace, recall57


class RecallTests(TestCase):
    def test_memory(self):
        with TemporaryDirectory() as d, patch(
            "semantic41.embed", side_effect=FileNotFoundError
        ):
            p = Path(d) / "chat.db"
            cfg = dict(profiles={"Default": ""}, index=False)

            def ask(session, q):
                return Assistant(cfg, p).ask(q, session, "Local tools", "Default")[1]

            history(p, "a", append=("Where is the solar battery?", "Workshop rack"))
            for i in range(12):
                history(p, "a", append=(f"Which book {i}?", "Fiction"))
            self.assertIn("Workshop rack", ask("a", "/recall solar battery"))
            self.assertNotIn("Workshop rack", ask("b", "/recall solar battery"))
            self.assertEqual(len(history(p, "a")), 6)
            ask("a", "/teach favorite color = orange")
            self.assertIn("orange", ask("a", "/recall favorite color"))
            ask("a", "/forget favorite color")
            self.assertNotIn("orange", ask("a", "/recall favorite color"))
            history(p, "a", clear=True)
            self.assertFalse(recall57.search(p, "a", "solar battery"))

    def test_edit(self):
        with TemporaryDirectory() as d, patch(
            "semantic41.embed", side_effect=ImportError
        ):
            p = Path(d) / "db"
            for body in ("red", "blue"):
                workspace.project(
                    p,
                    "a",
                    dict(action="saveEntry", table="notes", title="Paint", body=body),
                )
                self.assertEqual(recall57.search(p, "a", "paint")[0][2], body)
