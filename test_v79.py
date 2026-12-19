from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import books, choice79
from assistant import Assistant


class BookChoice(TestCase):
    def test_session(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "lib.db"
            book = Path(tmp) / "Astronomy.txt"
            book.write_text(
                "Mars is called the Red Planet because of iron oxide on its surface."
            )
            books.learn(db, "science", book)
            bot = Assistant(dict(profiles={"Default": ""}, index=False), db)
            for choices, i in [
                ("Venus | Mars | Jupiter", 2),
                ("Mars | Jupiter | Venus", 1),
            ]:
                cmd = "/bookchoice Which planet is called the Red Planet? | " + choices
                route, result = bot.ask(cmd, "science", "Local tools", "Default")
                self.assertEqual(route, "Open-book choice")
                self.assertIn(f"choice {i}: Mars", result)
                self.assertIn("Astronomy.txt · book 1", result)
                self.assertIn(book.read_text(), result)
                other = bot.ask(cmd, "other", "Local tools", "Default")[1]
                self.assertIn("Compact prediction only", other)
                self.assertNotIn("Astronomy", other)

    def test_ambiguous(self):
        with patch(
            "books.candidates",
            return_value=[("Stars", 1, 1, "text", "Two planets are Venus and Mars.")],
        ), patch("choice10.predict", return_value=1):
            self.assertEqual(
                choice79.select(None, "s", "Which planets?", ["Venus", "Mars"]),
                (1, None, None),
            )

    def test_invalid(self):
        for text in ("", "test | a", "test | | b", "q" + " | x" * 9):
            self.assertIn("Use /bookchoice", choice79.respond(None, "s", text))
