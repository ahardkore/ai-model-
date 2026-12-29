import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from assistant import Assistant
import packs08 as kb


class Packs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / "references.db"
        self.meta = dict(title="Local", source="Unit test", license="CC0", version="1")

    def load(self, slug, data, fmt="jsonl", **kwargs):
        file = self.root / ("records." + fmt)
        file.write_text(data)
        with kb.connect(self.db) as db:
            return kb.install(db, slug, file, dict(self.meta, **kwargs))

    def test_checksum_manifest(self):
        for name, meta in kb.CATALOG.items():
            path = kb.ROOT / (name + ".jsonl.gz")
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), meta["sha256"], name)
            self.assertTrue(meta["license"] and meta["source"] and meta["rows"])

    def test_formats_and_comparison(self):
        row = dict(subject="Quartz", relation="site", value="North")
        self.assertEqual(
            self.load("alpha", json.dumps([row, dict(row, subject="  QUARTZ ")]), "json"), 1
        )
        self.load("beta", "subject,relation,value\nQuartz,site,South\n", "csv")
        self.load(
            "gamma",
            "<facts><fact><subject>North</subject><relation>city</relation><value>Oslo</value></fact></facts>",
            "xml",
        )
        answer = kb.reply(self.db, "/comparefacts Quartz | site")
        self.assertIn("Different recorded values", answer)
        self.assertIn("alpha 1", answer)
        self.assertIn("beta 1", answer)
        path = kb.reply(self.db, "/chain Quartz > site > city")
        self.assertIn("Oslo", path)
        self.assertIn("gamma 1", path)
        self.assertNotIn("South", path)

    def test_atomic_replace_and_fts(self):
        row = json.dumps(dict(subject="car", relation="definition", value="old vehicle"))
        self.assertEqual(self.load("lex", row), 1)
        self.assertEqual(self.load("lex", row), "unchanged")
        with self.assertRaises(ValueError):
            self.load("lex", row + "\n{}", version="2")
        self.assertIn("old vehicle", kb.reply(self.db, "/know vehicle"))
        self.load("lex", row.replace("old vehicle", "new machine"), version="2")
        self.assertEqual(kb.evidence(self.db, "vehicle"), [])
        self.assertIn("lex 2", kb.reply(self.db, "/know machine"))
        with kb.connect(self.db) as db:
            kb.remove(db, "lex")
        self.assertEqual(kb.evidence(self.db, "machine"), [])

    def test_semantic_and_source_filter(self):
        self.load("lex", json.dumps(dict(subject="automobile", relation="synonym", value="car")))
        self.load(
            "facts", json.dumps(dict(subject="car", relation="definition", value="Road vehicle"))
        )
        self.assertIn("Road vehicle", kb.reply(self.db, "/know @facts automobile"))
        self.assertNotIn("[lex", kb.reply(self.db, "/know @facts automobile"))
        self.assertNotIn("Road vehicle", kb.reply(self.db, "/know @lex automobile"))
        self.assertEqual(kb.evidence(self.db, '"()*'), [])
        with kb.connect(self.db) as db:
            self.assertEqual(next(kb.examples(db, ["facts"]))["assistant"], "Road vehicle")

    def test_independent_citations(self):
        claim = json.dumps(dict(subject="Bergen", relation="country", value="Norway"))
        for slug in ["atlas", "map"]:
            self.load(slug, claim)
        answer = kb.reply(self.db, "/know Bergen")
        self.assertEqual(answer.count("Norway"), 1)
        self.assertIn("[atlas 1]", answer)
        self.assertIn("[map 1]", answer)

    def test_metadata(self):
        for args in [dict(license=""), dict(sha256="wrong")]:
            with self.assertRaises(ValueError):
                self.load("custom", "{}", **args)
        with self.assertRaises(ValueError):
            self.load("pi", "{}")

    def test_pack_assistant(self):
        with kb.connect(self.db) as db:
            for name in ["pi", "elements", "wikidata", "geonames"]:
                kb.install(db, name)
        a = Assistant(
            dict(profiles={"Test": ""}, packs_db=self.db, index=False), self.root / "chat.db"
        )

        def ask(q):
            return a.ask(q, "packs", "Local tools", "Test")[1]

        self.assertIn("BCM2712", ask("/know @pi Raspberry Pi 5 processor"))
        self.assertIn("Q17", ask("/know Japan | Wikidata ID"))
        self.assertIn("Tokyo", ask("/know Japan | capital"))
        self.assertIn("Fe", ask("What is the symbol of iron?"))
        self.assertIn("Experimental choice", ask("/choose Which is a city? | Oslo | Fast"))
        self.assertIn("BCM2712", ask("/ground BCM2712"))

    def test_related(self):
        self.load(
            "nqtest", json.dumps(dict(subject="where is Paris", relation="answer", value="France"))
        )
        with kb.connect(self.db) as db:
            self.assertEqual(kb.related(db, "what is the"), [])
            self.assertEqual(kb.related(db, "where is Paris"), [])

    def test_install_all_installs_subset_and_isolates_failures(self):
        slugs = ("rdkit", "adafruit")
        for slug in slugs:
            self.assertIn(slug, kb.CATALOG)
        catalog = {slug: kb.CATALOG[slug] for slug in slugs}
        catalog["boguspack"] = dict(
            title="Bogus", source="unit test", license="CC0", version="1", sha256="0" * 64
        )
        with mock.patch.object(kb, "CATALOG", catalog), kb.connect(self.db) as db:
            first = kb.install_all(db)
            self.assertEqual(sorted(first["installed"]), sorted(slugs))
            self.assertEqual(first["unchanged"], [])
            self.assertEqual(sorted(first["errors"]), ["boguspack"])
            second = kb.install_all(db)
            self.assertEqual(second["installed"], [])
            self.assertEqual(sorted(second["unchanged"]), sorted(slugs))
            self.assertEqual(sorted(second["errors"]), ["boguspack"])


if __name__ == "__main__":
    unittest.main()
