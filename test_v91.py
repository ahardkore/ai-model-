import itertools
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import stable91


class Mirrored(TestCase):
    def test_permutations(self):
        def logits(engine, q, options):
            return np.array([10, 2, 1, 0]) + np.array(
                [8 if x == "Paris" else 0 for x in options]
            )

        with patch("teacher11.logits", side_effect=logits):
            for opts in itertools.permutations(["Paris", "London", "Tokyo", "Berlin"]):
                self.assertEqual(
                    opts[stable91.predict(None, "Capital of France?", opts)], "Paris"
                )

    def test_invalid(self):
        self.assertIn("Use /stablechoice", stable91.choose(None, "Question | A | "))
