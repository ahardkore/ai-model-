from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from zipfile import ZipFile
from unittest.mock import patch
import windows_book_jobs as jobs


@unittest.skipUnless(os.name == 'nt', 'requires Windows job objects')
class BookJobs(unittest.TestCase):
    def wait(self, manager, token):
        for _ in range(400):
            result = manager.get(token, 'owner')
            if result['state'] == 'done':
                return result
            time.sleep(.05)
        self.fail('book import did not finish')

    def test_real_text_import_and_session_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manager = jobs.WindowsBookJobs(root / 'jobs', timeout=30)
            folder = tempfile.TemporaryDirectory()
            (Path(folder.name) / 'upload').write_text('A small garden grows in spring. ' * 100, encoding='utf8')
            db = root / 'owner.db'
            token = manager.start(db, 'owner', folder, 'garden.txt', False)
            with self.assertRaisesRegex(ValueError, 'Unknown job'):
                manager.get(token, 'different')
            result = self.wait(manager, token)
            self.assertNotIn('error', result, result)
            with closing(sqlite3.connect(db)) as conn:
                row = conn.execute('SELECT session,name,chars FROM books').fetchone()
            self.assertEqual(row[:2], ('owner', 'garden.txt'))
            self.assertGreater(row[2], 100)
            self.assertFalse((manager.root / token / 'upload').exists())

    def test_docx_import_and_failed_import_preserves_existing_books(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manager = jobs.WindowsBookJobs(root / 'jobs', timeout=30)
            db = root / 'owner.db'
            folder = tempfile.TemporaryDirectory()
            with ZipFile(Path(folder.name) / 'upload', 'w') as archive:
                archive.writestr('word/document.xml',
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    '<w:body><w:p><w:r><w:t>Grove keeps the garden green.</w:t></w:r></w:p></w:body></w:document>')
            token = manager.start(db, 'owner', folder, 'garden.docx', False)
            self.assertNotIn('error', self.wait(manager, token))
            folder = tempfile.TemporaryDirectory()
            (Path(folder.name) / 'upload').write_bytes(b'not a zip document')
            token = manager.start(db, 'owner', folder, 'broken.docx', False)
            self.assertIn('error', self.wait(manager, token))
            with closing(sqlite3.connect(db)) as conn:
                rows = conn.execute('SELECT name FROM books WHERE session=?', ('owner',)).fetchall()
            self.assertEqual(rows, [('garden.docx',)])

    def test_cancel_and_cross_process_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            worker = root / 'worker.py'
            worker.write_text('from windows_job import wait_for_authorization\nimport time\nwait_for_authorization()\ntime.sleep(120)\n', encoding='utf8')
            with patch.object(jobs, 'WORKER', worker), patch.dict(os.environ, {'PYTHONPATH': str(Path(__file__).resolve().parent)}):
                manager = jobs.WindowsBookJobs(root / 'jobs', timeout=30)
                other = jobs.WindowsBookJobs(root / 'jobs', timeout=30)
                folder = tempfile.TemporaryDirectory()
                (Path(folder.name) / 'upload').write_text('private', encoding='utf8')
                token = manager.start(root / 'db', 'owner', folder, 'x.txt', False)
                second = tempfile.TemporaryDirectory()
                (Path(second.name) / 'upload').write_text('other', encoding='utf8')
                with self.assertRaisesRegex(ValueError, 'already running'):
                    other.start(root / 'db', 'owner', second, 'x.txt', False)
                manager.get(token, 'owner', cancel=True)
                self.assertIn('interrupted', self.wait(manager, token)['error'])
                self.assertFalse((manager.root / token / 'upload').exists())


if __name__ == '__main__':
    unittest.main()
