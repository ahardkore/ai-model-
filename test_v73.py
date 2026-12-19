from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import books, book73, mobile20


class LibraryAnswers(TestCase):
    def test_winning_source(self):
        rows = [
            ("Draft", 1, 1, "page 3", "Jo moved to Paris."),
            ("Diary", 2, 8, "page 12", "Jo moved to Rome."),
        ]
        with patch("books.candidates", return_value=rows), patch(
            "mobile20.load"
        ) as load:
            load.return_value.scored.side_effect = lambda body, q: (
                (100, "Rome", body) if "Rome" in body else (0, "Paris", body)
            )
            self.assertEqual(
                books.command(None, "s", "/findanswer Where did Jo move?"),
                "Rome [Diary · book 2 · page 12 #8] “Jo moved to Rome.”",
            )

    def test_book_filter(self):
        with TemporaryDirectory() as d:
            db = Path(d) / "db"
            for title, place in [("one", "Boston"), ("two", "New York City")]:
                file = Path(d) / (title + ".txt")
                file.write_text(f"The workshop moved to {place} in 2018.")
                books.learn(db, "s", file)
            q = "/findanswer 2 Where did the workshop move?"
            with patch("mobile20.load", side_effect=ImportError):
                result = books.command(db, "s", q)
                self.assertIn("New York City [two.txt · book 2", result)
                self.assertNotIn("Boston", result)
                self.assertEqual(
                    books.command(db, "other", q), "No matching book text."
                )
            try:
                mobile20.load()
            except (ImportError, FileNotFoundError):
                return
            self.assertIn("New York City [two.txt · book 2", books.command(db, "s", q))

    def test_quote_required(self):
        with patch("mobile20.load") as load:
            load.return_value.scored.return_value = (20, "London", "Jo moved to Paris.")
            self.assertIsNone(
                book73.choose(
                    "Where did Jo move?", [("Book", 1, 2, "text", "Jo moved to Paris.")]
                )
            )
