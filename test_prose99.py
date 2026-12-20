import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import prose99, sources98, evidence97


class Prose(unittest.TestCase):
    def test_sections(self):
        self.assertEqual(
            list(
                prose99.paragraphs(
                    [
                        dict(
                            type="section",
                            has_parts=[
                                dict(type="table", value="omit"),
                                dict(type="paragraph", value=" yes "),
                            ],
                        )
                    ]
                )
            ),
            ["yes"],
        )

    def test_atomic(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "index.db"
            with patch.object(
                prose99,
                "records",
                return_value=[("Example", "A pond nearby", "source")],
            ):
                self.assertEqual(prose99.build(None, path), (1, 1))
            with patch.object(prose99, "records", return_value=[]), self.assertRaises(
                ValueError
            ):
                prose99.build(None, path)
            self.assertEqual(evidence97.shortlist("pond", path)[0][0], "Example")

    def test_additive(self):
        prior = [(str(i), "text", "old") for i in range(4)]
        fresh = [
            (str(i), "text", "Wikipedia contributors · CC BY-SA 4.0 · revision")
            for i in range(2)
        ]
        self.assertEqual(sources98.displayed(fresh + prior), fresh[:1] + prior[:3])
        self.assertEqual(sources98.displayed(prior), prior[:3])
        self.assertEqual(sources98.displayed(fresh), fresh)
