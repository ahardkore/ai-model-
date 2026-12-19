import unittest, tempfile
from pathlib import Path
import dense28, packs08, rank28


class DenseTests(unittest.TestCase):
    def test_version(self):
        with tempfile.TemporaryDirectory() as tmp, packs08.connect(":memory:") as db:
            path = Path(tmp) / "test.npz"
            self.assertEqual(dense28.dense(db, "query", path), [])
            db.execute("insert into packs(name,sha256) values('nq','one')")
            db.execute(
                "insert into facts(pack,s,subject,ref) values('nq','who','Who','1')"
            )
            self.assertEqual(dense28.build(db, path), 1)
            self.assertEqual(dense28.dense(db, "who", path)[0]["ref"], "1")
            db.execute("update packs set sha256='two'")
            self.assertEqual(dense28.dense(db, "who", path), [])

    def test_fusion(self):
        a, b, c = [
            dict(ref=str(i), subject=t, value="x", v="x")
            for i, t in enumerate(["dog", "cat", "bird"])
        ]
        rows = dense28.fuse([a, b], [b, c])
        self.assertEqual(rows, [b, a, c])
        self.assertCountEqual(rank28.rank("cat", rows, [a, b], [b, c]), rows)
