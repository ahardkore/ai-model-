import unittest
from accuracy22 import audit, report, summary


class AccuracyTests(unittest.TestCase):
    def test_counts(self):
        row = dict(total=100, old=65, new=70, fixed=10, regressed=5, attempts=80)
        r = audit(row, 75)
        self.assertEqual((r["wrong"], r["unanswered"]), (10, 20))
        self.assertAlmostEqual(r["retention"], 60 / 65)
        self.assertTrue(r["blocked"])
        for changes in [
            dict(total=0),
            dict(new=69),
            dict(attempts=69),
            dict(regressed=-2),
            dict(total=72),
        ]:
            with self.assertRaises(ValueError):
                audit(row | changes, 75)

    def test_gate(self):
        row = dict(total=100, old=80, new=100, fixed=20, regressed=0)
        self.assertFalse(audit(row, 90, True)["blocked"])
        self.assertTrue(audit(row, 90)["blocked"])
        self.assertTrue(audit(row, 99, True)["blocked"])

    def test_historical(self):
        self.assertEqual(report()["results"]["Balanced choice"]["correct"], 66)
        self.assertIn("11/20", summary())
