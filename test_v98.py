from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import sources98
from assistant import Assistant


class Sources(TestCase):
    def test_excerpt(self):
        body = "Unrelated. " * 100 + "The artist painted the Mona Lisa."
        text = sources98.excerpt("Who painted the Mona Lisa?", body)
        self.assertIn("Mona Lisa", text)
        self.assertIn(text, body)

    def test_lookup(self):
        row = ("A B", "Painting by Jo.", "Wikipedia")
        with TemporaryDirectory() as d, patch("evidence97.INDEX", Path(d)), patch(
            "evidence97.shortlist", return_value=[row]
        ), patch("library47.lookup", return_value=[row]), patch(
            "cross74.scores", side_effect=ImportError
        ):
            app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
            route, text = app.ask(
                "/sources Who painted it?", "s", "Local tools", "Default"
            )
            self.assertEqual(route, "Reference passages")
            self.assertEqual(text.count(row[1]), 1)
            self.assertIn("/wiki/A_B", text)

    def test_missing(self):
        with TemporaryDirectory() as d, patch("evidence97.INDEX", Path(d) / "absent"):
            self.assertIn("Build", sources98.respond("Test?"))
