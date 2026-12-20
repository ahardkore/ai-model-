import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import infobox99
from assistant import Assistant


class InfoboxFields(unittest.TestCase):
    def test_flattens_named_fields_with_section_context(self):
        raw = json.dumps([
            {"type": "infobox", "has_parts": [
                {"type": "section", "name": "Personal details", "has_parts": [
                    {"type": "field", "name": "Occupation", "value": "  composer\n and writer "},
                    {"type": "field", "name": "Empty", "value": ""},
                    {"type": "field", "value": "unnamed"},
                ]},
                {"type": "field", "name": "Genre", "value": "jazz"},
            ]}
        ])
        self.assertEqual(
            list(infobox99.fields("Example", raw)),
            ["Personal details — Occupation: composer and writer", "Genre: jazz"],
        )

    def test_relation_question_parsing(self):
        self.assertEqual(infobox99.parse_question("Who is the director of Example Film?"), ("director", "Example Film"))
        self.assertEqual(infobox99.parse_question("What is Ada Lovelace's occupation?"), ("occupation", "Ada Lovelace"))
        self.assertEqual(infobox99.parse_question("Who composed The Example Album?"), ("composer", "The Example Album"))
        self.assertIsNone(infobox99.parse_question("How long is Example Film?"))

    def test_exact_entity_and_field_required(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "facts.db"
            with sqlite3.connect(path) as db:
                db.execute("CREATE VIRTUAL TABLE passages USING fts5(title,body,source unindexed)")
                db.executemany("INSERT INTO passages VALUES(?,?,?)", [
                    ("Example Film", "Film — Directed by: Ada Director", "source-rev"),
                    ("Example Film", "Film — Genre: drama", "source-rev"),
                    ("Other Example Film", "Film — Directed by: Wrong Person", "source-rev"),
                ])
            self.assertEqual(
                infobox99.answer("Who directed Example Film?", path),
                "Ada Director — Example Film · source-rev",
            )
            self.assertIsNone(infobox99.answer("Who directed Example?", path))

    def test_assistant_route_is_local_default_only(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "assistant._infobox_answer", return_value="jazz — Example · source-rev"
        ) as lookup:
            app = Assistant(
                {"profiles": {"Default": "", "Other": ""}, "index": False,
                 "packs_db": str(Path(folder) / "packs.db")},
                Path(folder) / "chat.db",
            )
            route, answer = app.ask("What is the genre of Example?", "s", "Local tools", "Default")
            self.assertEqual((route, answer), ("Infobox facts", "jazz — Example · source-rev"))
            lookup.assert_called_once()

    def test_atomic_index_and_too_small_input(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "infobox.db"
            with patch.object(
                infobox99, "records",
                return_value=(("Example", "Genre: jazz", "source") for _ in range(10000)),
            ):
                self.assertEqual(infobox99.build(Path("unused"), path), 10000)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM passages").fetchone()[0], 10000)
            path.write_bytes(b"preserve old index")
            with patch.object(infobox99, "records", return_value=[]), self.assertRaises(ValueError):
                infobox99.build(Path("unused"), path)
            self.assertEqual(path.read_bytes(), b"preserve old index")


if __name__ == "__main__":
    unittest.main()
