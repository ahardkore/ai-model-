import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import hybrid92, books, library93, rank93
from assistant import Assistant


class LibraryRank(TestCase):
    def test_session_and_removal(self):
        with TemporaryDirectory() as tmp, patch(
            "semantic41.embed",
            side_effect=lambda texts: np.ones((len(texts), 4), dtype="f"),
        ):
            db = Path(tmp) / "db"
            file = Path(tmp) / "text.txt"
            for session, city in [("s", "Paris"), ("s", "London"), ("other", "Leeds")]:
                file.write_text(f"The station opened in {city}.")
                books.learn(db, session, file)
            self.assertEqual(hybrid92.build(db, "s"), 2)
            self.assertEqual(hybrid92.build(db, "s"), 0)
            self.assertEqual(hybrid92.build(db, "other"), 1)
            self.assertEqual(len(rank93.ranked(db, "s", "station")), 2)
            self.assertEqual([r[1] for r in rank93.ranked(db, "s", "station", 1)], [1])
            self.assertFalse(library93.indexed(db, "s", 3))
            books.command(db, "s", "/removebook 1")
            with closing(sqlite3.connect(db)) as con:
                self.assertEqual(
                    con.execute("SELECT count(*) FROM dense92 WHERE book=1").fetchone()[
                        0
                    ],
                    0,
                )
            self.assertTrue(library93.indexed(db, "other"))

    def test_chat(self):
        with TemporaryDirectory() as tmp, patch("mobile20.load"), patch(
            "semantic41.load"
        ), patch(
            "semantic41.embed", side_effect=lambda texts: np.ones((len(texts), 3))
        ), patch(
            "book81.read",
            side_effect=lambda net, q, rows: ("Venice", rows[0][-1], rows[0]),
        ):
            db = Path(tmp) / "db"
            file = Path(tmp) / "notes.txt"
            file.write_text("The workshop relocated to Venice.")
            books.learn(db, "s", file)
            app = Assistant(dict(profiles={"Default": ""}, index=False), db)

            def ask(q):
                return app.ask(q, "s", "Local tools", "Default")

            self.assertIn("1 new", ask("/indexbooks")[1])
            self.assertIn(
                "Venice [notes.txt", ask("/readbooks 1 Where did the workshop move?")[1]
            )
            self.assertEqual(
                ask("Where did the workshop move last winter?")[0], "Hybrid library"
            )
            self.assertIsNone(
                library93.answer(db, "s", "Where are elephants native?", automatic=True)
            )
