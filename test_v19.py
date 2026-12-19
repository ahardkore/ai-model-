import unittest, hashlib, json
from pathlib import Path
from unittest.mock import patch
import numpy as np
import extract18, extract19


class ContextTests(unittest.TestCase):
    def test_prior(self):
        for body in ("One", "A fox ran across the field. The fox was red."):
            q = "What color was the fox?"
            pairs, x = extract18.candidates(body, q)
            prior, f = extract19.features(body, q, pairs, x)
            self.assertEqual(extract18.pick(x), prior.argmax())
            self.assertTrue(np.isfinite(f).all())
            self.assertIn(extract19.select(body, q)[0], body)

    def test_override(self):
        w = dict(mu=0, std=1, a=np.ones((1, 1)), b=0, c=np.ones(1), threshold=0.5)
        with patch.object(extract19, "weights", return_value=w):
            self.assertEqual(
                extract19.pick(np.array([1, 0]), np.array([[0], [1.5]])), 0
            )
            self.assertEqual(
                extract19.pick(np.array([1, 0]), np.array([[0], [1.6]])), 1
            )

    def test_model(self):
        report = json.loads(Path("releases/v0.19/reading.json").read_text())
        self.assertEqual(
            report["training"]["sha256"],
            hashlib.sha256(extract19.MODEL.read_bytes()).hexdigest(),
        )
