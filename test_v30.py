import sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
import bio30


class BioSearchTests(unittest.TestCase):
    def test_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bio.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute(
                    "create table people(id integer primary key,name,title,summary,fields)"
                )
                db.executemany(
                    "insert into people values(?,?,?,?,?)",
                    [
                        (
                            1,
                            "jo smith",
                            "Jo Smith",
                            "Joseph Ray Smith (born March 3, 1888) was a pianist.",
                            "{}",
                        ),
                        (
                            2,
                            "ali lee artist",
                            "Ali Lee (artist)",
                            "Ali Lee (1900 -- 1980) was a painter.",
                            "{}",
                        ),
                    ],
                )
                db.commit()
            bio30.build(path)
            self.assertIn("Jo Smith", bio30.search("pianist", path))
            self.assertIn("Jo Smith", bio30.search("Joseph R Smith", path))
            self.assertEqual(
                bio30.lookup("What year was Joseph Ray Smith born?", path)[0], "1888"
            )
            self.assertIsNone(bio30.lookup("What year was Ali Lee born?", path))
            self.assertEqual(
                bio30.lookup("What year did Ali Lee (artist) die?", path)[0], "1980"
            )
