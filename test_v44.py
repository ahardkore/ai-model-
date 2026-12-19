import unittest, json
from collections import Counter
import audit44, accuracy22


class TransferExam(unittest.TestCase):
    def test_frozen(self):
        self.assertEqual(
            Counter(name for _, name, _, _ in audit44.cases()),
            {"FM 1": 10, "FM 7-0": 10, "FM 6-22": 10, "FM 7-22": 10},
        )

    def test_scores(self):
        r = json.loads((audit44.D / "results.json").read_bytes())
        details = r["details"]
        scores = r["scores"]
        self.assertEqual(
            [x["ref"] for x in details], [row[0] for row in audit44.cases()]
        )
        self.assertEqual(sum(x["new_correct"] for x in details), scores["new"])
        self.assertEqual(
            sum(x["ref"] == x["selected"] for x in details), scores["source"]
        )
        self.assertTrue(
            accuracy22.report()["results"]["Frozen manual transfer (40 new)"]["blocked"]
        )
