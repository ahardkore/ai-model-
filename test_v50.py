import unittest
from unittest.mock import patch
import bridge50


class PairTests(unittest.TestCase):
    def test_bridge(self):
        docs = [
            ("Riverbird", "Riverbird was written by Clara Stone."),
            ("Unrelated", "A writer born on an island."),
            ("Clara Stone", "Clara Stone grew up in Bristol."),
        ]
        q = "Where was the author of Riverbird born?"
        self.assertEqual(set(bridge50.select(q, docs)), {0, 2})
        with patch("mobile20.load", side_effect=FileNotFoundError):
            text = bridge50.respond(
                q + " | " + " | ".join(a + " :: " + b for a, b in docs)
            )
            self.assertIn("Bristol", text)
            self.assertNotIn("Unrelated", text)

    def test_missing(self):
        self.assertIn("Use /bridge", bridge50.respond("which? | only :: one"))

    def test_pair(self):
        self.assertEqual(set(bridge50.select("what?", [("x", ""), ("y", "")])), {0, 1})
