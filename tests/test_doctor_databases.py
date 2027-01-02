"""Doctor database check: read-only quick_check of Grove's SQLite files.

Fixtures are synthetic databases in a temp folder. Run with:

    python -m unittest tests.test_doctor_databases -v
"""
import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import grove_doctor


def _sound(path, rows=5):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE notes(x)')
    conn.executemany('INSERT INTO notes VALUES(?)', [(i,) for i in range(rows)])
    conn.commit()
    conn.close()
    return path


def _damage(path):
    raw = bytearray(path.read_bytes())
    raw[4096:4096 + 200] = b'\x00' * 200
    path.write_bytes(bytes(raw))
    return path


class DoctorDatabases(unittest.TestCase):

    def test_sound_databases_are_reported_as_sound(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            _sound(base / 'assistant.db')
            _sound(base / 'nested' / 'packs.db')
            result = grove_doctor.database_health(base)
            self.assertTrue(result['exists'])
            self.assertEqual(result['checked'], 2)
            self.assertEqual(result['problems'], [])
            self.assertFalse(result['truncated'])

    def test_a_damaged_database_is_a_named_problem_and_a_recommendation(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            _sound(base / 'assistant.db')
            _damage(_sound(base / 'knowledge.db'))
            result = grove_doctor.database_health(base)
            self.assertEqual([p['name'] for p in result['problems']], ['knowledge.db'])
            report = {'databases': result}
            keys = [item['key'] for item in grove_doctor.recommend(report)]
            self.assertIn('database_unsound', keys)
            self.assertIn('database_unsound', grove_doctor.RECOMMENDATIONS)
            line = [row for row in '\n'.join(grove_doctor.summary({'databases': result})).splitlines()
                    if 'databases' in row][0]
            self.assertIn('1 problem(s)', line)
            self.assertIn('knowledge.db', line)

    def test_a_file_named_db_that_is_not_sqlite_is_a_problem(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / 'fake.db').write_bytes(b'not a database at all')
            result = grove_doctor.database_health(base)
            self.assertEqual(len(result['problems']), 1)
            self.assertEqual(result['problems'][0]['name'], 'fake.db')

    def test_the_check_never_changes_the_database(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            target = _damage(_sound(base / 'knowledge.db'))
            before = hashlib.sha256(target.read_bytes()).hexdigest()
            grove_doctor.database_health(base)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), before)
            self.assertFalse((base / 'knowledge.db-wal').exists())
            self.assertFalse((base / 'knowledge.db-journal').exists())

    def test_the_scan_is_bounded_and_says_so(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            for index in range(4):
                _sound(base / ('db%d.db' % index))
            result = grove_doctor.database_health(base, limit=2)
            self.assertEqual(result['checked'], 2)
            self.assertTrue(result['truncated'])
            line = [row for row in '\n'.join(grove_doctor.summary({'databases': result})).splitlines()
                    if 'databases' in row][0]
            self.assertIn('first 2 only', line)

    def test_a_missing_data_folder_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            result = grove_doctor.database_health(Path(folder) / 'absent')
            self.assertFalse(result['exists'])
            self.assertEqual(result['checked'], 0)

    def test_the_dashboard_path_does_not_run_the_check(self):
        from unittest.mock import patch
        with patch.object(grove_doctor, 'database_health') as check:
            grove_doctor.collect(probe=False, root=Path(tempfile.gettempdir()))
            check.assert_not_called()


if __name__ == '__main__':
    unittest.main()
