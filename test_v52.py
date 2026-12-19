import unittest
from compare_docs52 import compare, respond


class Comparison(unittest.TestCase):
    def test_ages(self):
        docs = [
            ("Jo", "Jo (born June 1, 1950) was a writer."),
            ("Sam", "Sam (March 3, 1930 – April 2, 2011) was a painter."),
        ]
        for order in [(0, 1), (1, 0)]:
            self.assertEqual(compare("Who was born first?", docs, order)[0], "Sam")
            self.assertEqual(compare("Who is younger?", docs, order)[0], "Jo")

    def test_units(self):
        result = respond(
            "Which has a larger population? | A :: population of 1.2 million | B :: population of 750,000"
        )
        self.assertIn("answer: A", result)
        self.assertIn("750000", result)

    def test_incomplete(self):
        for text in ["unknown", "formed in 1980"]:
            self.assertIsNone(
                compare(
                    "Which formed first?",
                    [("A", "formed in 1980"), ("B", text)],
                    (0, 1),
                )
            )
