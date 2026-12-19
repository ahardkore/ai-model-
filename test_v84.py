from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock
from types import SimpleNamespace
import numpy as np
from assistant import Assistant
import books, book81, paragraph81, paragraph83
from contextlib import closing
import sqlite3


class Reading(TestCase):
    def test_bounds(self):
        rows = [("A", 1, 1, "p", "A"), ("B", 2, 1, "p", "B")]
        net = Mock()
        net.tokenizer.encode.return_value = SimpleNamespace(ids=[5], offsets=[(0, 1)])
        net.infer.return_value = np.array([8, 4]), np.array([0, 10])
        self.assertEqual(book81.read(net, "q", rows), ("B", "B", rows[1]))

    def test_reassembly(self):
        chunks = [
            (1, "a", "First.\n"),
            (2, "a", "\nSecond is "),
            (3, "a", "long.\n\nThird."),
            (4, "b", "Fourth."),
        ]
        self.assertEqual(
            list(paragraph83.joined(chunks)),
            [
                (1, "a", "First."),
                ("2–3", "a", "Second is long."),
                (3, "a", "Third."),
                (4, "b", "Fourth."),
            ],
        )

    def test_indexes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "db"
            file = Path(tmp) / "book.txt"
            for city in ["Bergen", "Vienna"]:
                file.write_text(f"The workshop moved to {city}.")
                books.learn(path, "me", file)
            for mod in (paragraph81, paragraph83):
                self.assertEqual(len(mod.candidates(path, "me", "workshop")), 2)
                self.assertEqual(mod.candidates(path, "other", "workshop"), [])
                self.assertIn(
                    "Vienna", mod.candidates(path, "me", "workshop", 2)[0][-1]
                )
            books.command(path, "me", "/removebook 1")
            with closing(sqlite3.connect(path)) as db:
                for version in (81, 83):
                    self.assertEqual(
                        db.execute(f"select book from paragraphs{version}").fetchall(),
                        [(2,)],
                    )
            with patch("book81.mobile20.load", side_effect=ImportError):
                app = Assistant(dict(profiles={"Default": ""}, index=False), path)
                self.assertIn(
                    "Install MobileBERT",
                    app.ask(
                        "/readbooks Where is the workshop?",
                        "me",
                        "Local tools",
                        "Default",
                    )[1],
                )
