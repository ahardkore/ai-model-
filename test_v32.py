import hashlib, json, unittest
import accuracy22, geo32, packs08


class GeographyTests(unittest.TestCase):
    def test_names(self):
        for label in ("Japan", "日本", "JPN", "JP"):
            self.assertEqual(
                geo32.lookup("What is the capital of " + label + "?"), ["Tokyo"]
            )
        self.assertEqual(
            geo32.lookup("Which country has Tokyo as its capital?"), ["Japan"]
        )
        self.assertEqual(geo32.lookup("capital of Atlantis"), [])
        self.assertEqual(len(geo32.lookup("capitals of South Africa")), 3)

    def test_atlas(self):
        rows, *_ = geo32.atlas()
        self.assertEqual(len(rows), 250)
        for row in rows.values():
            self.assertTrue(set(row["borders"]) <= rows.keys())
        self.assertIn(
            "CAD", packs08.reply(":memory:", "/geo What currency is used in Canada?")
        )
        self.assertIn("Austria", geo32.lookup("Which countries border Germany?"))

    def test_evidence(self):
        report = json.loads((accuracy22.ROOT / "v0.32/results.json").read_bytes())
        self.assertEqual(
            report["atlas"], hashlib.sha256(geo32.DATA.read_bytes()).hexdigest()
        )
        self.assertFalse(
            accuracy22.report()["results"]["Capitals · local names"]["blocked"]
        )
