import unittest
from unittest.mock import Mock, patch
import evidence33 as reader


class EvidenceTests(unittest.TestCase):
    def test_source_alignment(self):
        rows = [("A", "first text"), ("B", "second text")]
        model = Mock()
        model.scored.side_effect = [
            (1, "first", "first text"),
            (5, "second", "second text"),
        ]
        with patch.object(reader, "wiki", return_value=rows), patch.object(
            reader.mobile20, "load", return_value=model
        ):
            result = reader.respond("Which?")
        self.assertIn("second\nB\n“second text”", result)
        self.assertNotIn("first", result)

    def test_missing(self):
        self.assertEqual(reader.manual("what is the"), [])
        self.assertIsNone(reader.best([]))
        model = Mock()
        model.scored.return_value = (9, "absent", "excerpt")
        self.assertEqual(reader.evaluate(model, "which?", [("A", "excerpt")]), [])

    def test_manual(self):
        self.assertTrue(
            any(
                "platoon training meetings" in body
                for ref, body in reader.manual(
                    "Who conducts platoon training meetings?"
                )
            )
        )
