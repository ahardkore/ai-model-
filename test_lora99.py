from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
import numpy as np
import train_lora99, reference_lora99, related99, lora99, qwen09
from assistant import Assistant


class AdapterTests(TestCase):
    def test_gradient(self):
        rng = np.random.default_rng(99)
        h, x, a, b, norm, head = [
            rng.normal(size=s) for s in [(4, 3), (4, 5), (2, 3), (5, 2), (5,), (9, 5)]
        ]

        def loss():
            return train_lora99.loss(h, x, np.array([2, 8, 1, 4]), a, b, norm, head)

        for p, g in zip((a, b), loss()[2:]):
            for index in np.ndindex(p.shape):
                old = p[index]
                p[index] = old + 1e-5
                plus = loss()[0].mean()
                p[index] = old - 1e-5
                minus = loss()[0].mean()
                p[index] = old
                self.assertAlmostEqual(g[index], (plus - minus) / 2e-5, places=6)

    def test_context(self):
        prompt = lora99.messages("Who painted this?")
        engine = Mock()
        engine.tokenize.return_value = [1, 2]
        engine.n_ctx.return_value = 193
        with patch(
            "reference_lora99.example", return_value=("Who painted that", "Tara", 1)
        ):
            self.assertEqual(
                reference_lora99.prepare(engine, "unused", prompt), (prompt, None)
            )
            engine.n_ctx.return_value = 1024
            augmented, note = reference_lora99.prepare(engine, "unused", prompt)
            self.assertEqual(augmented[-1], prompt[-1])
            self.assertEqual(len(prompt), 2)
            self.assertIn("Tara", note)

    def test_exclusion(self):
        with patch(
            "rank13.candidates", return_value=[{"subject": "Who built the bridge"}]
        ):
            self.assertIsNone(related99.lookup(None, "Who built the bridge?"))

    def test_chat(self):
        with TemporaryDirectory() as d, patch(
            "reference_lora99.example", return_value=("Who painted that", "Tara", 1)
        ) as lookup, patch("qwen09.complete", return_value="Alex"):
            app = Assistant(
                dict(
                    index=False,
                    profiles={"Reference QA": "Short", "Default": ""},
                    models={qwen09.NAME: "fake.gguf"},
                    packs_db=Path(d) / "packs",
                ),
                Path(d) / "chat",
            )
            app.loaded = qwen09.NAME
            app.engine = Mock()
            app.engine.tokenize.return_value = [1]
            app.engine.n_ctx.return_value = 2048

            def ask(profile):
                return app.ask(
                    "Who painted the Mona Lisa?", profile, qwen09.NAME, profile
                )[1]

            self.assertEqual(ask("Default"), "Alex")
            lookup.assert_not_called()
            value = ask("Reference QA")
            self.assertTrue(value.startswith("Alex\n\nRelated example"))
            self.assertIn("Tara", value)

    def test_missing(self):
        engine = Mock()
        prompt = lora99.messages("Who painted the Mona Lisa?")
        with TemporaryDirectory() as d, patch("context99.retrieve", return_value=None):
            self.assertEqual(
                reference_lora99.prepare(engine, Path(d) / "absent", prompt),
                (prompt, None),
            )


import unittest


class QualifierTests(unittest.TestCase):
    def test_transfer_distinctions(self):
        from reference_lora99 import qualifiers

        for term in ("son", "daughter", "first", "after", "1994"):
            self.assertNotEqual(
                qualifiers("Who played the lead?"),
                qualifiers("Who played the lead " + term + "?"),
            )
