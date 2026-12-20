import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from assistant import Assistant, _reference_passage


class ReferenceFallback(unittest.TestCase):
    def app(self, folder):
        return Assistant({"profiles": {"Default": "", "Other": ""}, "index": False}, Path(folder) / "chat.db")

    def test_default_local_tools_returns_attributed_extract(self):
        hit = ("A known answer", "Example page · DBpedia 2014\n“Quoted source text.”", 4.1, 5.2, 2.0, 0.8)
        with TemporaryDirectory() as folder, patch("assistant._reference_passage", return_value=hit):
            app = self.app(folder)
            route, answer = app.ask("Who directed this example film?", "s", "Local tools", "Default")
        self.assertEqual(route, "Reference passages")
        self.assertTrue(answer.startswith("A known answer\n\nSuggested extract · Example page · DBpedia 2014"))

    def test_relevance_cutoff(self):
        with patch("blend99.prose", return_value=("weak", "page", 2.99, 9.0, 2.0, 0.9)):
            self.assertIsNone(_reference_passage("Who wrote this book?"))
        with patch("blend99.prose", return_value=("weak confidence", "page", 4.0, 9.0, 1.49, 0.9)):
            self.assertIsNone(_reference_passage("Who wrote this book?"))
        with patch("blend99.prose", return_value=("weak verifier", "page", 4.0, 1.0, 1.5, 0.49)):
            self.assertIsNone(_reference_passage("Who wrote this book?"))
        with patch("blend99.prose", return_value=("strong", "page", 3.0, 1.0, 1.5, 0.5)):
            self.assertEqual(_reference_passage("Who wrote this book?")[0], "strong")

    def test_not_used_for_other_models_profiles_or_commands(self):
        with TemporaryDirectory() as folder, patch("assistant._reference_passage") as passage:
            app = self.app(folder)
            app.ask("Who directed this example film?", "s", "Local tools", "Other")
            app.ask("/sources Who directed this example film?", "s", "Local tools", "Default")
        passage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
