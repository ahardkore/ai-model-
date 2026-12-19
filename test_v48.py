import unittest
import fact48, packs08


class Evidence(unittest.TestCase):
    def test_mentions(self):
        rows = [
            dict(value=x, v=x.lower(), subject="who wrote the novel")
            for x in ["Jane Austen", "Aust", "novel", "Jane Austin"]
        ]
        body = "The novel was written by Jane Austen."
        _, boost, quotes = fact48.signals(
            "who wrote the novel", rows, [("Novel", body, "Encyclopedia")]
        )
        self.assertGreater(boost[0], 0)
        self.assertEqual(quotes[0][:2], ("Novel", "Encyclopedia"))
        self.assertIn(quotes[0][2], body)
        self.assertEqual(quotes[1:], [None] * 3)

    def test_absent(self):
        rows = [dict(value="Paris", subject="capital of France", v="paris")]
        _, boost, quotes = fact48.signals("capital of France", rows, [])
        self.assertEqual(boost[0], 0)
        self.assertEqual(quotes, [None])
