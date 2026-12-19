import unittest, sqlite3, tempfile, json
from contextlib import closing
from pathlib import Path
import bio29, fetch29


class BioTests(unittest.TestCase):
    def test_lookup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "index.db"
            self.assertIsNone(bio29.lookup("Who was Jane?", path))
            with closing(sqlite3.connect(path)) as db:
                db.execute("create table people(id,name,title,summary,fields)")
                db.executemany(
                    "insert into people values(?,?,?,?,?)",
                    [
                        (1, "jane", "Jane", "Jane (born June 3, 1984)", "{}"),
                        (
                            2,
                            "alex",
                            "Alex",
                            "Alex",
                            json.dumps({"birth_date": "3 april 1812"}),
                        ),
                        (3, "jo", "Jo", "J", "{}"),
                        (4, "jo", "Jó", "Jo", "{}"),
                    ],
                )
                db.commit()
            self.assertEqual(bio29.lookup("What year was Jane born?", path)[0], "1984")
            self.assertEqual(
                bio29.lookup("When was Alex born?", path)[0], "3 april 1812"
            )
            self.assertIsNone(bio29.lookup("Who was Jo?", path))
            self.assertIsNone(bio29.lookup("Where was Jane born?", path))
            with self.assertRaises(ValueError):
                fetch29.verify(path)
