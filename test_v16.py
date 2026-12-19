import tempfile, sqlite3, unittest
from contextlib import closing
from pathlib import Path
import evidence16


class EvidenceTests(unittest.TestCase):
    def test_search(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "db"
            self.assertEqual(evidence16.search("where is Paris", path), [])
            with closing(sqlite3.connect(path)) as db:
                db.execute(
                    "create virtual table passages using fts5(title,body,source unindexed)"
                )
                db.execute(
                    "insert into passages values('Paris','Paris is the capital of France.','test')"
                )
                db.commit()
            self.assertEqual(evidence16.search("what is the", path), [])
            self.assertEqual(
                evidence16.search("capital of France?", path)[0][2], "Paris"
            )
            self.assertIn(
                "test · Paris", evidence16.read("capital of France?", path)[1]
            )
