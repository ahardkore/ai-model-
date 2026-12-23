"""Small standalone baseline for daily numeric development experiments."""
import unittest
from numeric_range import RangeFloat


class ArithmeticBaseline(unittest.TestCase):
    def test_normal_operations(self):
        self.assertEqual(RangeFloat(2)*3, 6)
        self.assertEqual(3*RangeFloat(2), 6)
        self.assertEqual(RangeFloat(6)/3, 2)
        self.assertEqual(6/RangeFloat(3), 2)

    def test_legitimate_zeros(self):
        self.assertEqual(RangeFloat(0)*2, 0)
        self.assertEqual(RangeFloat(2)*0, 0)
        self.assertEqual(RangeFloat(0)/2, 0)

    def test_underflow(self):
        with self.assertRaisesRegex(ValueError, 'underflow'):
            RangeFloat(1e-200)*1e-200
        with self.assertRaisesRegex(ValueError, 'underflow'):
            RangeFloat(1e-200)/1e200

    def test_division_by_zero(self):
        with self.assertRaises(ZeroDivisionError):
            RangeFloat(1)/0


if __name__ == '__main__':
    unittest.main()
