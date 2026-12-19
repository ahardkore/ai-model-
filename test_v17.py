import hashlib, json, unittest
from pathlib import Path
from unittest.mock import patch
import rank17, evidence16


class PassageTests(unittest.TestCase):
    def test_model(self):
        report = json.loads(Path("releases/v0.17/train.json").read_text())
        self.assertEqual(
            hashlib.sha256(rank17.MODEL.read_bytes()).hexdigest(), report["sha256"]
        )
        self.assertEqual(rank17.rerank("test", []), [])
        rows = [
            (0.7, 1, "Paris", "Paris is the capital of France.", "sample"),
            (0.2, 0, "Fish", "Fish swim.", "sample"),
        ]
        ranked = rank17.rerank("capital of France?", rows)
        self.assertCountEqual(rows, ranked)
        self.assertEqual(ranked[0], rows[0])
        with patch("teacher11.synthesize", return_value="Paris") as generate:
            evidence16.generate(None, "capital of France?", lambda q: ranked)
            self.assertIn("Paris", generate.call_args.args[2][0])
