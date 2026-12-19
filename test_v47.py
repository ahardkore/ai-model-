import unittest, sqlite3
from contextlib import closing
import library47 as m


class SearchTests(unittest.TestCase):
    def test_titles(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(
                "create virtual table passages using fts5(title,body,source unindexed)"
            )
            db.executemany(
                "insert into passages values(?,?,?)",
                [
                    (1992, "A year", "archive"),
                    ("Mythology", "A body of myths", "wiki"),
                    ("Other mythology", "mythology mythology", "wiki"),
                ],
            )
            self.assertEqual(m.search("What is mythology?", db)[0][0], "Mythology")
            self.assertEqual(m.search("1992", db)[0][0], "1992")
            self.assertEqual(m.search("?", db), [])

    def test_merge(self):
        row = ("Physics", "The study of matter", "Wikipedia")
        self.assertEqual(m.merge("physics", [[row], [row]]), [row])
