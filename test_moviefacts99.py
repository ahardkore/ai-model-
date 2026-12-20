import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import moviefacts99
from assistant import Assistant


class MovieFacts(unittest.TestCase):
    def database(self, path):
        with sqlite3.connect(path) as db:
            db.executescript(
                "CREATE TABLE facts(subject_key TEXT,subject TEXT,relation TEXT,object TEXT,"
                "PRIMARY KEY(subject_key,subject,relation,object)) WITHOUT ROWID;"
                "CREATE INDEX subject_lookup ON facts(subject_key,relation);"
            )
            db.executemany(
                "INSERT INTO facts VALUES(?,?,?,?)",
                [
                    ("kismet", "Kismet", "director", "William Dieterle"),
                    ("kismet", "Kismet", "actor", "Marlene Dietrich"),
                    ("kismet", "Kismet", "actor", "Ronald Colman"),
                    ("the kiss", "The Kiss", "director", "John Doe"),
                    ("the kiss", "The Kiss (1998 film)", "director", "Jane Doe"),
                ],
            )

    def test_exact_subject_relation_and_source_attribution(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "movie.db"
            self.database(path)
            answer = moviefacts99.answer("Who directed Kismet?", path)
            self.assertTrue(answer.startswith("William Dieterle — Kismet"))
            self.assertIn("CC BY 3.0", answer)
            self.assertIn(moviefacts99.REVISION, answer)
            self.assertIsNone(moviefacts99.answer("Who directed Kism?", path))
            self.assertIsNone(moviefacts99.answer("What is the capital of Kismet?", path))

    def test_multivalue_relation_is_an_explicit_list_and_title_collision_abstains(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "movie.db"
            self.database(path)
            actors = moviefacts99.answer("Who starred in Kismet?", path)
            self.assertIn("Marlene Dietrich; Ronald Colman", actors)
            self.assertIsNone(moviefacts99.answer("Who directed The Kiss?", path))

    def test_assistant_route_is_local_default_only(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "assistant._moviefacts_answer", return_value="William Dieterle — Kismet · source"
        ) as lookup:
            app = Assistant(
                {"profiles": {"Default": "", "Other": ""}, "index": False,
                 "packs_db": str(Path(folder) / "packs.db")},
                Path(folder) / "chat.db",
            )
            route, value = app.ask("Who directed Kismet?", "s", "Local tools", "Default")
            self.assertEqual(route, "Movie facts")
            self.assertIn("William Dieterle", value)
            lookup.reset_mock()
            app.ask("Who directed Kismet?", "other", "Local tools", "Other")
            lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
