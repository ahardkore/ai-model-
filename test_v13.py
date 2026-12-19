import unittest
from unittest.mock import patch
import rank13, answers13


class RankTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(rank13.related(None, "what is the"), [])

    def test_single(self):
        row = dict(subject="who wrote Hamlet", value="Shakespeare", v="shakespeare")
        with patch.object(rank13, "candidates", return_value=[row]):
            self.assertEqual(rank13.related(None, "author of Hamlet"), [row])

    def test_read(self):
        with patch.object(
            answers13.teacher11, "complete", return_value="Ada"
        ) as complete:
            self.assertEqual(
                answers13.extract(None, "Ada wrote it.", "Who wrote it?"), "Ada"
            )
            self.assertIn("Ada wrote it.", complete.call_args.args[1][0]["content"])
