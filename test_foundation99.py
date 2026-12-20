from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import expand99, verify99, train_verify99, quality99, context99


class Foundation(TestCase):
    def test_index(self):
        with TemporaryDirectory() as d, patch("expand99.INDEX", Path(d) / "db"):
            old = [("Sample", "A", "Wikipedia")]
            self.assertEqual(expand99.candidates("What is amber?", old), old)
            with closing(sqlite3.connect(expand99.INDEX)) as db, db:
                db.execute(
                    "create virtual table passages using fts5(title,body,source unindexed)"
                )
                db.execute(
                    "insert into passages values('Amber','Amber is fossil resin','DBpedia 2014')"
                )
            rows = expand99.candidates("What is amber?", old)
            self.assertEqual(rows[1][2], "DBpedia 2014")
            self.assertEqual(expand99.candidates("What is amber?", rows), rows)

    def test_verifier(self):
        q = "Who painted the sea?"
        body = "Elena painted the sea. David composed a sonata."
        self.assertIsNone(verify99.estimate(q, "Elen", body))
        self.assertIn("no matching", verify99.describe(q, "Nobody", body))
        self.assertGreater(
            verify99.estimate(q, "Elena", body), verify99.estimate(q, "David", body)
        )
        self.assertEqual(len(verify99.features(q, "Elena", body)), 54)

    def test_contrasts(self):
        body = "Paris and Madrid"
        data = [
            dict(
                paragraphs=[
                    dict(
                        context=body,
                        qas=[
                            dict(
                                question="Which city in " + country + "?",
                                answers=[dict(text=city)],
                            )
                            for country, city in [
                                ("France", "Paris"),
                                ("Spain", "Madrid"),
                            ]
                        ],
                    )
                ]
            )
        ]
        self.assertEqual(len(list(train_verify99.pairs(data, set()))), 2)
        self.assertFalse(list(train_verify99.pairs(data, {body})))

    def test_grading(self):
        options = ["Blue", "Sky blue", "Green", "Black"]
        parse = quality99.parse
        for text in ["B", "B. Sky blue", "Sky blue."]:
            self.assertEqual(parse(text, options)[0], "Sky blue")
        for text in ["A. Sky blue", "Blue or green", "Unknown", ""]:
            self.assertIsNone(parse(text, options)[0])

    def test_suite(self):
        result = quality99.evaluate(
            lambda messages: "Blue",
            [("Q", "Blue", ["Blue", "Orange", "Red", "White"])] * 48,
        )
        c = result["consistency"]
        self.assertEqual(c["parsed_both_correct"], 12)
        self.assertEqual(c["valid_pair"], 0)

    def test_followup(self):
        import corroborate99

        rows = [("Sea", "Elena painted the sea.", "Book")]
        with patch("evidence97.shortlist", return_value=rows), patch(
            "expand99.candidates", return_value=rows
        ), patch("library47.lookup", return_value=[]):
            text = corroborate99.report(
                "Who painted the sea?", "Elena", "Some other title"
            )
            self.assertIn("after answering", text)
            self.assertIn(rows[0][1], text)
            self.assertNotIn(
                "after answering",
                corroborate99.report("Who painted the sea?", "Elena", rows[0][1]),
            )
