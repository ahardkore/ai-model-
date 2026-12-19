import unittest
from unittest.mock import patch
from fractions import Fraction
import arithmetic35 as solver


class WorkedTests(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(
            [solver.arithmetic12.calculate(code) for _, code in solver.EXAMPLES],
            [33, 15, 204, 24],
        )

    def test_response(self):
        with patch.object(
            solver.teacher11,
            "complete",
            return_value="```python\nx = 2\nanswer = x / 3\n```",
        ) as call:
            self.assertEqual(solver.predict(None, "share")[0], Fraction(2, 3))
            self.assertEqual(call.call_args.args[1][-1]["content"], "share")

    def test_invalid(self):
        for code in [
            "answer = 1 / 0",
            "answer = missing",
            "answer = print(5)",
            "answer =",
        ]:
            with patch.object(solver.teacher11, "complete", return_value=code):
                self.assertIsNone(solver.predict(None, "share"))
