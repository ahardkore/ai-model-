from fractions import Fraction
import unittest
from arithmetic37 import calculate


class ExactPrograms(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(
            calculate("x=1.000000000000000001\nanswer=x-1"), Fraction(1, 10**18)
        )
        self.assertEqual(calculate("answer=00012 + 0.00003"), Fraction("12.00003"))
        self.assertEqual(calculate("answer=(7//2)/(5//2)"), Fraction(3, 2))
        self.assertEqual(calculate("answer=1e-400*1e400"), 1)

    def test_invalid(self):
        for expr in ["open(1)", "True", "2**100", "1e999999", "x"]:
            with self.assertRaises(ValueError):
                calculate("answer=" + expr)
