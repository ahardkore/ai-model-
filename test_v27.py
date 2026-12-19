import hashlib, json, unittest
import intent27, accuracy22


class IntentTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(len(intent27.load()["labels"]), 150)
        for q, label in [
            ("set a timer for ten minutes", "timer"),
            ("flip a coin", "flip_coin"),
            ("spell dinosaur", "spelling"),
        ]:
            self.assertEqual(intent27.predict(q, True), label)
        self.assertIn("no action taken", intent27.respond("set a timer"))
        self.assertIn("Enter", intent27.respond("..."))

    def test_audit(self):
        data = json.loads((accuracy22.ROOT / "v0.27/intents.json").read_text())
        self.assertEqual(
            hashlib.sha256(intent27.MODEL.read_bytes()).hexdigest(), data["sha256"]
        )
        results = accuracy22.report()["results"]
        self.assertTrue(results["12 utility intents"]["blocked"])
        self.assertEqual(results["CLINC150 intent recognition"]["total"], 4477)
