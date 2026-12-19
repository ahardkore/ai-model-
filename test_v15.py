import unittest, sqlite3, tempfile
from contextlib import closing
from pathlib import Path
import music15, build15


class MusicTests(unittest.TestCase):
    def test_credits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            self.assertIsNone(music15.lookup("Who sang Example?", path))
            with closing(sqlite3.connect(path)) as db:
                db.execute("create table tracks(key,artist,song,peak,weeks,first)")
                db.executemany(
                    "insert into tracks values(?,?,?,?,?,?)",
                    [
                        ("example", "Jo", "Example", 1, 8, "2001"),
                        ("example", "Lee", "Example", 2, 10, "1999"),
                        ("tie", "Jo", "Tie", 1, 8, "2001"),
                        ("tie", "Lee", "Tie", 1, 8, "1999"),
                    ],
                )
                db.commit()
            for q in (
                "Who wrote Example?",
                "Who sang Tie?",
                "Who originally sang Example?",
                "Who sang the original Example?",
            ):
                self.assertIsNone(music15.lookup(q, path))
            artist, source = music15.lookup("Who sings the song Example?", path)
            self.assertEqual(artist, "Jo")
            self.assertIn("multiple recordings", source)
            with self.assertRaises(ValueError):
                build15.build(path, path)
