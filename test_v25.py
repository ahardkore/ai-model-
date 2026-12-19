import hashlib, json, unittest
from pathlib import Path
import logic25, track24, accuracy22


class LogicTests(unittest.TestCase):
    def test_order(self):
        story = "A is larger than B. C fits inside B."
        self.assertEqual(logic25.solve(story, "Is C larger than A?")[0], "no")
        self.assertEqual(logic25.solve(story, "Does C fit in A?")[0], "yes")
        self.assertIsNone(
            logic25.solve(story + " C is larger than A.", "Is C larger than A?")
        )

    def test_rules(self):
        self.assertEqual(
            logic25.solve(
                "Mice are afraid of cats. Sam is a mouse.", "What is Sam afraid of?"
            )[0],
            "cat",
        )
        story = "Sam is a swan. Alex is a swan. Alex is white."
        self.assertIn(
            "Inductive guess", logic25.respond(story + " | What color is Sam?")
        )
        self.assertIsNone(
            logic25.solve(story + " Lou is a swan. Lou is black.", "What color is Sam?")
        )

    def test_plural(self):
        text = "Sarah went to the kitchen. Sarah picked up the keys. Sarah walked to the garage. Sarah dropped the keys. Sarah went to the office."
        self.assertEqual(track24.solve(text, "Where are the keys?")[0], "garage")

    def test_frozen(self):
        evidence = json.loads((accuracy22.ROOT / "v0.25/logic.json").read_text())
        self.assertEqual(
            hashlib.sha256(Path(logic25.__file__).read_bytes()).hexdigest(),
            evidence["solver_sha256"],
        )
        result = accuracy22.report()["results"]["Controlled English logic (bAbI)"]
        self.assertFalse(result["blocked"])
        self.assertEqual(result["unanswered"], 64)
