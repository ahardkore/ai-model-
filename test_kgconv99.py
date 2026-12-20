import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import kgconv99
from assistant import Assistant


class KGConvFacts(unittest.TestCase):
    def database(self, path):
        with sqlite3.connect(path) as db:
            db.executescript(
                "CREATE TABLE facts(subject TEXT,property TEXT,object TEXT,PRIMARY KEY(subject,property,object)) WITHOUT ROWID;"
                "CREATE TABLE entities(id TEXT PRIMARY KEY,label TEXT NOT NULL) WITHOUT ROWID;"
                "CREATE TABLE aliases(alias TEXT,entity TEXT,label TEXT,PRIMARY KEY(alias,entity)) WITHOUT ROWID;"
                "CREATE TABLE properties(id TEXT,alias TEXT,PRIMARY KEY(id,alias)) WITHOUT ROWID;"
                "CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT) WITHOUT ROWID;"
            )
            db.execute("INSERT INTO facts VALUES('Q30','P36','Q60')")
            db.execute("INSERT INTO entities VALUES('Q30','United States')")
            db.execute("INSERT INTO entities VALUES('Q60','Washington, D.C.')")
            db.execute("INSERT INTO aliases VALUES('united states','Q30','United States')")
            db.execute("INSERT INTO properties VALUES('P36','capital')")

    def test_exact_subject_and_relation_lookup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "facts.db"
            self.database(path)
            self.assertEqual(
                kgconv99.answer("What is the capital of United States?", path),
                "Washington, D.C. — Wikidata Q30 · P36 · Q60 · " + kgconv99.SOURCE,
            )
            self.assertIsNone(kgconv99.answer("What is the capital of States?", path))
            self.assertIsNone(kgconv99.answer("What is the genre of United States?", path))

    def test_ambiguous_subject_abstains(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "facts.db"
            self.database(path)
            with sqlite3.connect(path) as db:
                db.execute("INSERT INTO aliases VALUES('united states','Q31','United States')")
            self.assertIsNone(kgconv99.answer("What is the capital of United States?", path))

    def test_assistant_route_is_scoped_to_local_default(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "assistant._kgconv_answer", return_value="answer — Wikidata Q1 · P2 · Q3 · source"
        ) as lookup:
            app = Assistant(
                {"profiles": {"Default": "", "Other": ""}, "index": False,
                 "packs_db": str(Path(folder) / "packs.db")},
                Path(folder) / "chat.db",
            )
            route, value = app.ask("What is the capital of Example?", "s", "Local tools", "Default")
            self.assertEqual(route, "Wikidata facts")
            self.assertIn("Wikidata Q1", value)
            lookup.assert_called_once()
            lookup.reset_mock()
            app.ask("What is the capital of Example?", "other", "Local tools", "Other")
            lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
