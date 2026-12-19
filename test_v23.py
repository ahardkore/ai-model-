import unittest, json
from fractions import Fraction
from calculation23 import generated, score
from accuracy22 import ROOT, report
import math07, stem07


class CalculationTests(unittest.TestCase):
    def test_exact(self):
        for expr, answer in [
            ("0007+008", 15),
            ("1e-100*1e100", 1),
            ("(.2)(.3)", Fraction(3, 50)),
            ("(5-2)(4+3)", 21),
            ("0.0002+000.0003", Fraction(1, 2000)),
        ]:
            self.assertEqual(Fraction(math07.calculate(expr)), answer)
        self.assertEqual(stem07.dispatch(stem07.translate("/math (2+3)(7-4)")), "15")

    def test_suite(self):
        artifact = json.loads((ROOT / "v0.23/calculation.json").read_text())
        actual = score(generated(artifact["seed"]), math07.calculate)
        self.assertEqual(
            actual["scores"]["new"], artifact["generated"]["scores"]["total"]
        )
        self.assertFalse(report()["results"]["Exact decimal arithmetic"]["blocked"])
