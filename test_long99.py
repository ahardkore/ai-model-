from unittest import TestCase
from unittest.mock import patch
import numpy as np
import long99, evidence_chat99


class LongPassage(TestCase):
    def test_overlap(self):
        for body in ["x" * 32768, "The boat came back. " * 200, "New harbor " * 400]:
            parts = list(long99.sections(body))
            self.assertTrue(all(0 < len(p) <= 1350 and p in body for p in parts))
            self.assertTrue(parts[-1].endswith(body.strip()[-20:]))
            self.assertGreater(sum(map(len, parts)), len(body))

    def test_location(self):
        parts = [
            "Once. " * 150,
            "Twice. " * 130,
            "Tobin built the tower.",
            "Again. " * 100,
        ]
        body = "\n\n".join(parts)
        with patch("cross74.scores", return_value=np.array([0, 1, 9, 3])), patch(
            "adapt99.candidates",
            side_effect=lambda q, rows: (("Tobin", rows[0][-1], rows[0]), [], None),
        ) as fn:
            value = evidence_chat99.answer(
                None, "s", f"Passage: {body}\nQuestion: Who built the tower?"
            )
            self.assertEqual(fn.call_count, 3)
            self.assertIn("section 3", value)
            self.assertIn("“Tobin built the tower.”", value)

    def test_no_reranker(self):
        body = "One. " * 200 + "\n\n" + "Two. " * 200
        with patch("cross74.scores", side_effect=FileNotFoundError), patch(
            "adapt99.candidates", return_value=(None, [], None)
        ) as fn:
            self.assertIsNone(long99.extract("Where?", body))
            self.assertEqual(fn.call_args.args[1][0][-1], body)
