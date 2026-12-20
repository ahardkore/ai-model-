import unittest, tempfile, json
from pathlib import Path
from unittest.mock import patch
import scale99 as s, rank_scale99 as r, audit_scale99


class Scale(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "graph.db"
        self.rows = [
            (
                "Q1",
                "Ada Test",
                "example",
                [
                    ("birth place", "Rome", ""),
                    ("birth country", "Italy", "iso:IT"),
                    ("birth date", "1910-01-01", ""),
                ],
            ),
            ("iso:IT", "Italy", "sample", [("capital", "Rome", "")]),
            (
                "geo:1",
                "Pine Bay",
                "slice",
                [("country", "Italy", "iso:IT"), ("population", "1600", "")],
            ),
        ]
        s.build(self.path, self.rows)

    def test_chain(self):
        self.assertEqual(json.loads(s.query("stats", self.path))["edges"], 6)
        text = s.query("Ada Test > birth country > capital", self.path)
        self.assertIn("example", text)
        self.assertIn("sample", text)
        self.assertTrue(text.startswith("Rome\n"))
        self.assertTrue(
            s.query("Ada Test > birth place > capital", self.path).startswith(
                "No complete"
            )
        )

    def test_collision(self):
        s.build(
            self.path,
            self.rows
            + [
                (
                    "Q1",
                    "Ada Test",
                    "example",
                    [("birth place", "Milan", ""), ("birth place", "Rome", "")],
                )
            ],
        )
        self.assertEqual(json.loads(s.query("stats", self.path))["edges"], 7)
        self.assertTrue(
            s.query("Ada Test > birth place", self.path).startswith("Multiple records")
        )
        with patch.object(s, "INDEX", self.path), patch.object(r, "SOURCES", []):
            self.assertIsNone(r.answer("Where was Ada Test born?", False))

    def test_atomic(self):
        with self.assertRaises(ValueError):
            s.build(self.path, self.rows[:1])
        self.assertEqual(json.loads(s.query("stats", self.path))["edges"], 6)

    def test_offline(self):
        with patch.object(s, "INDEX", self.path), patch.object(r, "SOURCES", []):
            for q, value in [
                ("What year was Ada Test born?", "1910"),
                ("Where was Ada Test born?", "Rome"),
                ("What is the population of Pine Bay?", "1600"),
                ("Which country is Pine Bay in?", "Italy"),
            ]:
                self.assertEqual(r.answer(q, False).splitlines()[0], value)
            self.assertIsNone(r.answer("Where does Ada Test live?", False))
            self.assertIsNone(r.answer("What currency does Ada Test use?", False))

    def test_gradients(self):
        checks = audit_scale99.audit()
        extreme = checks.pop("extreme")
        self.assertAlmostEqual(extreme["loss"], extreme["reference"])
        for row in checks.values():
            self.assertTrue(row["mask_preserved"])
            self.assertLess(row["max_error"], 1e-7)

    def test_name_scope(self):
        s.build(
            self.path,
            self.rows
            + [("geo:2", "Brazil", "sample", [("country", "Italy", "iso:IT")])],
        )
        with patch.object(s, "INDEX", self.path), patch.object(r, "SOURCES", []):
            self.assertIsNone(r.answer("Which country is Brazil in?"))
            self.assertIsNone(r.answer("Which country is north of Pine Bay?"))
            self.assertIsNone(r.answer("What was the population of Pine Bay in 1950?"))
            self.assertIn(
                "Rome",
                r.answer("What is the capital of the country where Ada Test was born?"),
            )

    def test_ranker(self):
        with s.connect(self.path) as db:
            hit = r.candidates(db, "Where was Ada Test born?", False)
            self.assertEqual(r.choose(hit, False)[0].rel, "birth place")
