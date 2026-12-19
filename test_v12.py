import unittest
from fractions import Fraction
from unittest.mock import patch
import arithmetic12 as solver


class CalculationTests(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(
            solver.calculate("x = 0.1 + 0.2\nanswer = (x * 10 - 2) / 3"), Fraction(1, 3)
        )

    def test_reject(self):
        for code in (
            'answer = open("foo")',
            "import os",
            "answer = True",
            "answer = x",
            "answer = 10**999",
            "answer = (1).__class__",
            "x=1",
            "answer=1/0",
            "answer=" + "9" * 100,
        ):
            with self.subTest(code=code), self.assertRaises(
                (ValueError, ArithmeticError)
            ):
                solver.calculate(code)

    def test_abstention(self):
        with patch.object(solver, "generate", return_value="answer = "):
            self.assertIn("/program", solver.respond(None, "question"))
