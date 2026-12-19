import sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from facts14 import movie


class FilmTests(unittest.TestCase):
    def test_structured(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            self.assertIsNone(movie("Who directed Example?", path))
            with closing(sqlite3.connect(path)) as db:
                db.execute("create table films(title,kind,role,value,source)")
                db.executemany(
                    "insert into films values(?,?,?,?,?)",
                    [
                        ("example", "year", "", "1999", "A"),
                        ("example", "year", "", "2002", "B"),
                        ("example", "cast", "Sam Dee", "Jo", "C"),
                        ("example", "cast", "Sam Bee", "Lee", "C"),
                    ],
                )
                db.commit()
            self.assertIsNone(movie("When did Example come out?", path))
            self.assertIsNone(movie("Who played Sam in Example?", path))
            self.assertEqual(movie("Who played Sam Dee in The Example?", path)[0], "Jo")
