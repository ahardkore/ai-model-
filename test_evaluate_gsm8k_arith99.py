import unittest

from evaluate_gsm8k_arith99 import is_holdout, score


class GSM8KHoldout(unittest.TestCase):
    def test_partition_supports_fresh_parameterized_holdout(self):
        self.assertEqual(is_holdout("arbitrary", 7, 6), is_holdout("arbitrary", 7, 6))
        with self.assertRaises(ValueError):
            is_holdout("arbitrary", 1, 0)
        with self.assertRaises(ValueError):
            is_holdout("arbitrary", 7, 7)

    def test_partition_is_deterministic(self):
        questions = [f"problem {i}: compute {i}+2" for i in range(100)]
        heldout = [q for q in questions if is_holdout(q)]
        train = [q for q in questions if not is_holdout(q)]
        self.assertTrue(heldout)
        self.assertTrue(train)
        self.assertFalse(set(heldout) & set(train))
        self.assertEqual(heldout, [q for q in questions if is_holdout(q)])

    def test_aggregate_exact_scoring(self):
        rows = [
            {"question": "a", "answer": "work\n#### 5"},
            {"question": "b", "answer": "work\n#### 0.5"},
        ]
        result = score(rows, lambda q: (5, "x") if q == "a" else (0.5, "x"))
        self.assertEqual(result["n"], 2)
        self.assertEqual(result["exact"], 2)
        self.assertEqual(result["accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
