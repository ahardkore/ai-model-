import unittest
from unittest.mock import patch
import numpy as np
import transfer100 as t


class SemanticTransfer(unittest.TestCase):
    def test_absent(self):
        with patch("dense28.version", return_value=None), patch(
            "semantic41.embed"
        ) as embed:
            self.assertIsNone(t.pick(None, "Where is Paris?"))
            embed.assert_not_called()

    def test_no_self(self):
        from pathlib import Path

        q = "Who painted the Mona Lisa?"
        rows = [
            (dict(subject=q.lower()[:-1], value="same"), 1.0),
            (dict(subject="Who was the painter of Mona Lisa?", value="Leonardo"), 0.96),
        ]
        with patch("dense64.INDEX", Path(__file__)), patch(
            "dense28.version", return_value="snapshot"
        ), patch("dense28.load", return_value=("snapshot", None, None)), patch(
            "semantic41.embed", return_value=np.ones((1, 3))
        ), patch(
            "dense64.search", return_value=rows
        ):
            self.assertEqual(t.pick(None, q)[0], "Leonardo")
            rows.pop()
            self.assertIsNone(t.pick(None, q))

    def test_stale(self):
        from pathlib import Path

        with patch("dense64.INDEX", Path(__file__)), patch(
            "dense28.version", return_value="new"
        ), patch("dense28.load", return_value=("old", None, None)):
            self.assertIsNone(t.pick(None, "Who wrote the poem?"))
