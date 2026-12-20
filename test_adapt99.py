from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import books, adapt99, evidence_chat99, multiread99, reliability99
from assistant import Assistant


class EvidenceReader(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "chat"
        self.app = Assistant(
            dict(
                profiles={"Default": "", "Evidence reader": ""},
                index=False,
                packs_db=self.root / "packs",
            ),
            self.path,
        )

    def ask(self, text):
        return self.app.ask(text, "one", "Local tools", "Evidence reader")

    def test_pasted(self):
        body = "Tobin built the lighthouse."
        text = f"Passage: {body}\nQuestion: Who built the lighthouse?"
        with patch(
            "adapt99.candidates",
            side_effect=lambda q, rows: (("Tobin", body, rows[0]), [], None),
        ):
            route, value = self.ask(text)
            self.assertEqual(route, "Evidence reader")
            self.assertTrue(value.startswith("Tobin\n"))
            self.assertIn(body, value)
        with patch(
            "adapt99.candidates",
            return_value=(
                ("Bob", "Bob invented it.", ("Pasted", "test", body)),
                [],
                None,
            ),
        ):
            self.assertIsNone(evidence_chat99.answer(self.path, "one", text))

    def test_sessions(self):
        f = self.root / "notes.txt"
        for session, name in [("one", "Tobin"), ("two", "Joy")]:
            f.write_text(f"{name} built the lighthouse.")
            books.learn(self.path, session, f)
        q = "Who built the lighthouse?"
        with patch("cross74.scores", side_effect=ImportError), patch(
            "adapt99.candidates",
            side_effect=lambda q, rows: (("Tobin", rows[0][-1], rows[0]), [], None),
        ):
            route, value = self.ask(q)
            self.assertIn("Tobin", value)
            self.assertNotIn("Joy", value)
            self.assertEqual(route, "Evidence reader")
            books.command(self.path, "one", "/removebook 1")
            self.assertFalse(multiread99.retrieve(self.path, "one", q))

    def test_scores(self):
        low = ("weak", 3, -1, 1)
        high = ("strong", 7, 2, 24)
        self.assertEqual(multiread99.choose([low, high]), "strong")
        self.assertEqual(reliability99.band(low), "tentative match")
        self.assertEqual(reliability99.band(high), "stronger match")
        self.assertEqual(adapt99.load()["feature"].shape, (60, 47))
        with patch("select65.predict", return_value=np.array([-1.0, 2.0])):
            self.assertEqual(adapt99.select(("a", ["a", "b"], np.zeros((2, 39)))), "b")

    def test_default_unchanged(self):
        with patch("evidence_chat99.answer") as fn:
            self.app.ask("Who wrote Hamlet?", "s", "Local tools", "Default")
            fn.assert_not_called()

    def test_index_feedback(self):
        from memory import history

        with patch("library93.build", return_value="Indexed successfully"):
            self.assertEqual(
                self.ask("/indexbooks")[1], history(self.path, "one")[0][1]
            )
