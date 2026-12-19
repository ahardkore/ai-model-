import unittest
from compare_docs52 import extract, respond


class JoinedDates(unittest.TestCase):
    def test_comparison(self):
        a = "A (May 1, 1860December 24, 1929)"
        self.assertEqual(extract(a, "birth"), 1860)
        self.assertEqual(extract(a, "death"), 1929)
        docs = " | B :: B (1871–1901) | A :: " + a
        self.assertIn("answer: A", respond("Who was born first?" + docs))
        self.assertIn("answer: B", respond("Who died earlier?" + docs))

    def test_incomplete(self):
        self.assertIsNone(extract("A (May 1, 1860December)", "birth"))
