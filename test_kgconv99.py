import sqlite3
import tempfile
import unittest
from pathlib import Path

import kgconv99


class GenericKGRelations(unittest.TestCase):
    def make_index(self, folder, ambiguous_subject=False, conflicting=False):
        path = Path(folder) / "facts.db"
        with sqlite3.connect(path) as db:
            db.executescript(
                "CREATE TABLE aliases(alias TEXT,entity TEXT,label TEXT);"
                "CREATE TABLE entities(id TEXT,label TEXT);"
                "CREATE TABLE properties(id TEXT,alias TEXT);"
                "CREATE TABLE facts(subject TEXT,property TEXT,object TEXT);"
            )
            db.executemany("INSERT INTO aliases VALUES(?,?,?)", [
                ("hans bernhardt", "Q1", "Hans Bernhardt"),
                ("sport cyclist", "Q2", "sport cyclist"),
                ("professional cyclist", "Q3", "professional cyclist"),
            ] + ([ ("hans bernhardt", "Q9", "Hans Bernhardt") ] if ambiguous_subject else []))
            db.executemany("INSERT INTO entities VALUES(?,?)", [
                ("Q1", "Hans Bernhardt"),
                ("Q2", "sport cyclist"),
                ("Q3", "professional cyclist"),
            ])
            db.executemany("INSERT INTO properties VALUES(?,?)", [
                ("P106", "career"),
                ("P106", "profession"),
                ("P999", "career"),
            ] if conflicting else [("P106", "career"), ("P106", "profession")])
            db.execute("INSERT INTO facts VALUES('Q1','P106','Q2')")
            if conflicting:
                db.execute("INSERT INTO facts VALUES('Q1','P999','Q3')")
        return path

    def test_resolves_unlisted_exact_property_for_possessive_and_of_forms(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_index(folder)
            for question in (
                "What was Hans Bernhardt's career?",
                "What is the career of Hans Bernhardt?",
            ):
                answer = kgconv99.answer(question, path)
                self.assertIsNotNone(answer, question)
                self.assertIn("sport cyclist", answer)
                self.assertIn("Wikidata Q1 · P106 · Q2", answer)

    def test_ambiguous_subject_or_property_abstains(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_index(folder, ambiguous_subject=True)
            self.assertIsNone(kgconv99.answer("What was Hans Bernhardt's career?", path))
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_index(folder, conflicting=True)
            self.assertIsNone(kgconv99.answer("What was Hans Bernhardt's career?", path))


if __name__ == "__main__":
    unittest.main()
