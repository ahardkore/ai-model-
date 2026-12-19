import unittest
from progress35 import summarize


class Progress(unittest.TestCase):
    def test_unpaired(self):
        self.assertIn("No paired scores", summarize({"2": {"arithmetic35": True}}))

    def test_pairs(self):
        rows = {
            str(i): dict(arithmetic12=a, arithmetic35=b)
            for i, (a, b) in enumerate(
                [(None, True), (True, False), (False, None), (True, True)]
            )
        }
        rows["4"] = {"arithmetic35": True}
        text = summarize(rows)
        self.assertIn("4/1319", text)
        self.assertIn("/word35 2/4", text)
        self.assertIn("Fixed 1 · lost 1 · unanswered 1 → 1", text)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            summarize({"0": {"arithmetic35": "false"}})
