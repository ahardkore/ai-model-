import unittest, sqlite3, tempfile
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import bio31


class ArchiveTests(unittest.TestCase):
    def test_dates(self):
        first = ("4 august 1961", "source")
        second = ("1961-08-04", "birth date · source")
        self.assertFalse(bio31.conflict(first, second))
        self.assertTrue(bio31.conflict(("August 5, 1961", "source"), second))
        with patch("bio31.bio30.lookup", return_value=first), patch(
            "bio31.lookup", return_value=("1960", "birth date · other")
        ):
            self.assertIn("Conflicting dates", bio31.respond("When was Jo born?"))

    def test_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("create table entries(name,label,qid,birth_date)")
                db.executemany(
                    "insert into entries values(?,?,?,?)",
                    [
                        ("jo", "Jo", "Q1", "1912-02-03"),
                        ("jo", "Jo", "Q2", "1934-02-03"),
                    ],
                )
                db.commit()
            self.assertIsNone(bio31.lookup("When was Jo born?", path))
            self.assertEqual(bio31.lookup("What year was Q2 born?", path)[0], "1934")
