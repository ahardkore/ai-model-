import unittest
from answer43 import refine


class SpanTests(unittest.TestCase):
    def test_modifiers(self):
        for q, v, quote, expected in [
            ("How far?", "25 miles", "It is nearly 25 miles away", "nearly 25 miles"),
            (
                "Which doctor attended?",
                "Mary Jones",
                "Doctor Mary Jones arrived",
                "Doctor Mary Jones",
            ),
            ("Which engine?", "diesel", "a diesel engine", "diesel engine"),
            ("What guide?", "2-5. TM 10", "2-5. TM 10", "TM 10"),
        ]:
            actual = refine(q, v, quote)
            self.assertEqual(actual, expected)
            self.assertIn(actual, quote)

    def test_ambiguity(self):
        self.assertEqual(refine("How far?", "10", "about 10 to 100 miles"), "10")
