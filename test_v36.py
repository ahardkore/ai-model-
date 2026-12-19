import unittest
from unittest.mock import patch
import arithmetic36 as solver


class RetryTests(unittest.TestCase):
    def test_zero(self):
        with patch.object(
            solver.arithmetic12, "predict", return_value=(0, "answer=0")
        ), patch.object(solver.arithmetic35, "predict") as retry:
            self.assertIn("answer=0", solver.respond(None, "q"))
            retry.assert_not_called()

    def test_retry(self):
        with patch.object(
            solver.arithmetic12, "predict", return_value=None
        ), patch.object(
            solver.arithmetic35, "predict", side_effect=[(2, "answer=2"), None]
        ):
            self.assertIn("worked-example retry", solver.respond(None, "q"))
            self.assertIn("Neither", solver.respond(None, "q"))

    def test_wrong_is_not_missing(self):
        self.assertEqual(
            solver.replay(
                [
                    (False, True),
                    (True, False),
                    (None, True),
                    (None, False),
                    (None, None),
                ]
            ),
            dict(correct=2, total=5, retries=3, recovered=1, wrong_retry=1, missing=1),
        )
