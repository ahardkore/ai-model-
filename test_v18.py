import hashlib, json, unittest
from pathlib import Path
import extract18, extract10


class JointReaderTests(unittest.TestCase):
    def test_artifact(self):
        report = json.loads(Path("releases/v0.18/reading.json").read_text())
        self.assertEqual(
            hashlib.sha256(extract18.MODEL.read_bytes()).hexdigest(),
            report["training"]["sha256"],
        )
        d = report["dev"]
        self.assertEqual(d["old"] + d["fixed"] - d["regressed"], d["new"])

    def test_candidates(self):
        for body in (
            "Ada",
            "Paris is in France.",
            "Ada Lovelace wrote notes on the Analytical Engine in 1843.",
        ):
            q = "Who wrote the notes?"
            pairs, x = extract18.candidates(body, q)
            self.assertEqual(len(pairs), len(x))
            self.assertLessEqual(len(x), 32)
            i, j = pairs[0]
            self.assertEqual(body[i:j], extract10.select(body, q)[0])
            self.assertIn(extract18.select(body, q)[0], body)
        self.assertIn("Use /extract", extract18.respond("missing"))
