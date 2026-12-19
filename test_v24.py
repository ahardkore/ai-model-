import unittest
from track24 import solve, respond


class TrackingTests(unittest.TestCase):
    def test_history(self):
        story = "Jo grabbed the red ball. Jo went to the main hall. Jo walked to the park. Jo put down the red ball. Jo went to the gym."
        self.assertEqual(solve(story, "Where is the red ball?")[0], "park")
        self.assertEqual(
            solve(story, "Where was the red ball before the park?")[0], "main hall"
        )
        self.assertEqual(solve(story, "Where is Jo?")[0], "gym")

    def test_unresolved(self):
        self.assertIsNone(solve("Alex took the cup.", "Where is the cup?"))
        self.assertIsNone(solve("Alex went to the gym.", "Where is Jo?"))
        self.assertIn("Use /track", respond("not a story"))

    def test_transfer(self):
        story = "Ana went to the lab. Ana grabbed a pen. Ana dropped the pen. Leo went to the lab. Leo took the pen. Leo returned to the office."
        self.assertEqual(solve(story, "Where is the pen?")[0], "office")
