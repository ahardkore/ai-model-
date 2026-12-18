from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from knowledge import rebuild, search, correction
from memory import history


class Knowledge(unittest.TestCase):
    def test_documents(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            db = root/'index.db'
            note = root/'manual.md'
            note.write_text('The fan is green.\n\nA red button.')
            self.assertEqual(rebuild(root, db), 2)
            self.assertEqual(search(db, 'green')[0], ('manual.md', 'The fan is green.'))
            note.unlink()
            rebuild(root, db)
            self.assertEqual(search(db, 'green'), [])

    def test_corrections(self):
        with TemporaryDirectory() as folder:
            db = Path(folder)/'chat.db'
            correction(db, 'a', '/teach Name = Finch')
            self.assertEqual(correction(db, 'a', 'name'), 'Finch')
            self.assertIsNone(correction(db, 'b', 'name'))
            history(db, 'a', clear=True)
            self.assertIsNone(correction(db, 'a', 'name'))
