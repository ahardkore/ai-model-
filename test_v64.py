from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import sqlite3
import numpy as np
import dense64


class DenseIndex(TestCase):
    def test_index(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(
            """create table packs(name,sha256); insert into packs values('nq','version');
        create table facts(pack,s,subject); insert into facts values('nq','b','bb'),('nq','a','a');"""
        )
        with TemporaryDirectory() as d, patch(
            "semantic41.embed", return_value=np.eye(2)
        ):
            path = Path(d) / "test.npz"
            dense64.build(db, path)
            rows = dense64.search(db, np.array([0, 1]), path)
            self.assertEqual([r["s"] for r, _ in rows], ["b", "a"])
            db.execute("update packs set sha256='other'")
            with self.assertRaises(ValueError):
                dense64.search(db, np.ones(2), path)

    def test_ranking(self):
        items = [("a", 4, 0.6, None), ("b", 1, 0.7, None)]
        self.assertEqual(dense64.pick(items)[0], "a")
        self.assertEqual(dense64.pick(items, 80)[0], "b")
