import unittest
import rank42


class RankingTests(unittest.TestCase):
    def test_shortlist(self):
        q = "Who conducts platoon training meetings?"
        rows = rank42.evidence33.manual(q, limit=12)
        ordered = rank42.rank(q, rows)
        self.assertCountEqual(rows, ordered)
        self.assertTrue(any("excerpt 196" in ref for ref, _ in ordered[:4]))
        self.assertEqual(
            rank42.features(q, rows).shape, (len(rows), len(rank42.load()))
        )

    def test_empty(self):
        self.assertEqual(rank42.manual("what is the"), [])
        self.assertIn("No matching", rank42.respond(""))
