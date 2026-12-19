from fractions import Fraction
import hashlib, json, tempfile, unittest
from pathlib import Path
import numpy as np
from assistant import Assistant
import choice10, extract10, program10, word09
from quantities10 import solve


class Accuracy10(unittest.TestCase):
    def test_count_composition(self):
        for question, expected in [
            ("I have 12 boxes of 6 pencils each. I sell 15. How many pencils remain?", 57),
            ("A crate contains 8 red and 4 blue toys. How many toys?", 12),
            ("A train carries 30 people. 6 people leave. How many remain?", 24),
            ("Sam has 13 cards and buys 9 more. How many cards does Sam have now?", 22),
            ("24 sweets are split evenly between 6 friends. How many sweets each?", 4),
            ("One bag contains 8 seeds. How many seeds are in 11 bags?", 88),
            ("What is 12.5% of 40?", 5),
            ("eight divided by three", Fraction(8, 3)),
            ("9 minus 9", 0),
        ]:
            self.assertEqual(program10.predict(question)[0], expected, question)
        self.assertIn("undefined", program10.respond("10 divided by 0"))
        self.assertIsNone(solve("What is the capital of Peru?"))
        self.assertIsNone(solve("I have 2 bags of 10 marbles each. How many bags?"))

    def test_program_evaluation(self):
        nums = list(map(Fraction, [3, 0, 8]))
        for code in program10.basic(3):
            expected = word09.calculate(code, nums)
            result = program10.describe(code, nums)
            self.assertEqual(result and result[0], expected and expected[0])
        self.assertIsNotNone(
            program10.predict("Jon spent 5 dollars on 2 items and got 7 dollars back.")
        )

    def test_choice_equivariance(self):
        q = "Which animal barks?"
        answers = ["oak", "rose", "wheat", "dog"]
        np.testing.assert_allclose(
            choice10.features(q, answers), choice10.features(q, answers[::-1])[::-1], atol=1e-4
        )
        self.assertEqual(choice10.predict(q, answers), 3)
        self.assertTrue(np.isfinite(choice10.features("?", ["!", "!!"])).all())

    def test_native_reader_matches_training(self):
        try:
            import torch
        except ImportError:
            self.skipTest("optional torch")
        import reader10

        params = extract10.weights()
        width = params["start.weight"].shape[1]
        net = reader10.Reader(width)
        net.load_state_dict({k: torch.from_numpy(v) for k, v in params.items()})
        net.eval()
        for n in (1, 2, 31):
            x = np.random.default_rng(101).normal(size=(n, width)).astype("f")
            with torch.no_grad():
                expected = net(torch.from_numpy(x)[None], torch.ones((1, n), dtype=torch.bool))[
                    0
                ].numpy()
            np.testing.assert_allclose(extract10.neural(x, params), expected, atol=1e-5)

    def test_assistant_routes(self):
        with tempfile.TemporaryDirectory() as d:
            bot = Assistant({"profiles": {"Test": ""}, "index": False}, Path(d) / "session.db")

            def ask(q):
                return bot.ask(q, "test", "Local tools", "Test")

            for cmd in ("/word", "/program"):
                self.assertIn("answer: 63 ", ask(cmd + " 9 times 7")[1])
            for version, cmd in [("v0.10", "/choose"), ("v0.9", "/choose09")]:
                self.assertEqual(
                    ask(cmd + " Which is a city? | Oslo | Fast")[0], "Choice " + version
                )
            self.assertEqual(
                ask("/extract09 Paris is in France. | Where is Paris?")[0], "Extract v0.9"
            )

    def test_model_digests(self):
        for name, paths in [
            ("arithmetic", [program10.MODEL]),
            ("choice", [choice10.BANK, choice10.MODEL]),
            ("reading", [extract10.MODEL]),
        ]:
            report = json.loads(Path("releases/v0.10", name + ".json").read_text())
            for path in paths:
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), report["sha256"][path.name]
                )
