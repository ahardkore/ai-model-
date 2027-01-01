"""Cold handover bundles: export/verify/restore round trips and refusals.

Fixtures are synthetic program and data folders in a temp directory, so
the tests never touch the real installation. Run with:

    python -m unittest tests.test_handover -v
"""
import json
import tempfile
import unittest
from pathlib import Path

import grove_handover


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content)
    return path


class Handover(unittest.TestCase):

    def _fixture(self, base):
        program = base / 'program'
        data = base / 'store'
        _write(program / 'VERSION', '1.8.0\n')
        _write(program / 'settings.json', json.dumps({
            'coordinator_machine': 'gpu-box',
            'data_root': '/mnt/grove-data',
            'environment': {
                'GROVE_PREVIEW_TOKEN': 's3cret-token',
                'GROVE_BRAVE_SEARCH_KEY': 'brave-key',
                'GROVE_OLLAMA_HOST': '127.0.0.1',
            },
        }))
        _write(program / 'improvement.json', '{"model": "x"}')
        _write(program / 'cluster.json', '{"workers": [{"id": "gpu-box"}]}')
        _write(data / 'assistant.db', b'sqlite-bytes')
        _write(data / 'improvement' / 'state.json', '{"paused": true}')
        _write(data / 'applications' / 'demo' / 'app.py', 'print("hi")')
        _write(data / 'training.lock', '')
        _write(data / '__pycache__' / 'junk.pyc', b'junk')
        return program, data

    def test_export_redacts_secrets_and_skips_transient_files(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            manifest = grove_handover.build_bundle(program, data, bundle)
            self.assertEqual(manifest['grove_version'], '1.8.0')
            self.assertEqual(sorted(manifest['redacted_environment']),
                             ['GROVE_BRAVE_SEARCH_KEY', 'GROVE_PREVIEW_TOKEN'])
            self.assertEqual(manifest['skipped_files'], 2)
            self.assertNotIn('training.lock', manifest['data_files'])
            bundled = json.loads((bundle / 'config' / 'settings.json').read_text())
            self.assertIsNone(bundled['environment']['GROVE_PREVIEW_TOKEN'])
            self.assertIsNone(bundled['environment']['GROVE_BRAVE_SEARCH_KEY'])
            self.assertEqual(bundled['environment']['GROVE_OLLAMA_HOST'], '127.0.0.1')
            self.assertEqual(bundled['coordinator_machine'], 'gpu-box')
            self.assertTrue(grove_handover.verify_bundle(bundle)['ok'])

    def test_verify_reports_tampering_and_missing_files(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            grove_handover.build_bundle(program, data, bundle)
            _write(bundle / 'data' / 'assistant.db', b'tampered')
            result = grove_handover.verify_bundle(bundle)
            self.assertFalse(result['ok'])
            self.assertTrue(any('assistant.db' in p for p in result['problems']))
            (bundle / 'config' / 'cluster.json').unlink()
            result = grove_handover.verify_bundle(bundle)
            self.assertTrue(any('cluster.json' in p for p in result['problems']))

    def test_restore_round_trip_clears_designation_and_keeps_backups(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            grove_handover.build_bundle(program, data, bundle)
            new_program = base / 'new-program'
            new_data = base / 'new-store'
            _write(new_program / 'settings.json', '{"fresh": true}')
            result = grove_handover.restore_bundle(bundle, new_program, new_data)
            self.assertEqual(result['restored_data_files'], 3)
            self.assertTrue(result['designation_cleared'])
            self.assertEqual((new_data / 'assistant.db').read_bytes(), b'sqlite-bytes')
            self.assertFalse((new_data / 'training.lock').exists())
            restored = json.loads((new_program / 'settings.json').read_text())
            self.assertNotIn('coordinator_machine', restored)
            self.assertIsNone(restored['environment']['GROVE_PREVIEW_TOKEN'])
            backup = new_program / 'settings.json.pre-handover'
            self.assertTrue(backup.is_file())
            self.assertEqual(json.loads(backup.read_text()), {'fresh': True})
            self.assertTrue((new_program / 'cluster.json').is_file())

    def test_restore_refuses_nonempty_data_without_force(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            grove_handover.build_bundle(program, data, bundle)
            new_program = base / 'new-program'
            new_data = base / 'new-store'
            _write(new_data / 'precious.db', b'keep me')
            with self.assertRaises(grove_handover.HandoverError):
                grove_handover.restore_bundle(bundle, new_program, new_data)
            grove_handover.restore_bundle(bundle, new_program, new_data, force=True)
            self.assertEqual((new_data / 'precious.db').read_bytes(), b'keep me')
            self.assertEqual((new_data / 'assistant.db').read_bytes(), b'sqlite-bytes')

    def test_restore_refuses_tampered_bundle_without_force(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            grove_handover.build_bundle(program, data, bundle)
            _write(bundle / 'data' / 'assistant.db', b'tampered')
            with self.assertRaises(grove_handover.HandoverError):
                grove_handover.restore_bundle(bundle, base / 'p', base / 'd')
            result = grove_handover.restore_bundle(bundle, base / 'p', base / 'd', force=True)
            self.assertTrue(result['verification_problems'])

    def test_export_refuses_nonempty_bundle_dir(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            program, data = self._fixture(base)
            bundle = base / 'bundle'
            _write(bundle / 'something.txt', 'already here')
            with self.assertRaises(grove_handover.HandoverError):
                grove_handover.build_bundle(program, data, bundle)

    def test_export_excludes_weights_and_backup_folders(self):
        with tempfile.TemporaryDirectory() as folder:
            program, data = self._fixture(Path(folder))
            _write(data / 'models' / 'big.gguf', b'weights')
            _write(data / 'backups' / 'grove-backup-old.zip', b'zip-bytes')
            _write(data / 'notes.md', 'keep me')
            bundle = Path(folder) / 'bundle'
            manifest = grove_handover.build_bundle(program, data, bundle)
            self.assertEqual(manifest['excluded_weights'], 1)
            self.assertNotIn('models/big.gguf', manifest['data_files'])
            self.assertNotIn('backups/grove-backup-old.zip', manifest['data_files'])
            self.assertIn('notes.md', manifest['data_files'])

    def test_zip_round_trip_and_traversal_rejected(self):
        import zipfile
        with tempfile.TemporaryDirectory() as folder:
            program, data = self._fixture(Path(folder))
            bundle = Path(folder) / 'bundle'
            grove_handover.build_bundle(program, data, bundle)
            zip_path = Path(folder) / 'backup.zip'
            grove_handover.zip_bundle(bundle, zip_path)
            dest = Path(folder) / 'dest'
            grove_handover.extract_bundle_zip(zip_path, dest)
            self.assertTrue(grove_handover.verify_bundle(dest)['ok'])
            evil = Path(folder) / 'evil.zip'
            with zipfile.ZipFile(evil, 'w') as archive:
                archive.writestr('../escape.txt', 'x')
                archive.writestr('manifest.json', '{}')
            with self.assertRaises(grove_handover.HandoverError):
                grove_handover.extract_bundle_zip(evil, Path(folder) / 'dest2')
            self.assertFalse((Path(folder) / 'escape.txt').exists())

    def test_create_backup_zip_rotates_oldest(self):
        from datetime import datetime, timedelta, timezone
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            program, data = self._fixture(Path(folder))
            backups = Path(folder) / 'backups'

            class Clock:
                def __init__(self):
                    self.moment = datetime(2027, 1, 1, tzinfo=timezone.utc)

                def now(self, tz=None):
                    value = self.moment
                    self.moment += timedelta(seconds=1)
                    return value

            with patch.object(grove_handover, 'datetime', Clock()):
                for _ in range(4):
                    zip_path, _manifest = grove_handover.create_backup_zip(program, data, backups, keep=3)
            remaining = sorted(p.name for p in backups.glob('grove-backup-*.zip'))
            self.assertEqual(len(remaining), 3)
            self.assertEqual(zip_path.name, remaining[-1])

    def test_missing_manifest_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(grove_handover.HandoverError):
                grove_handover.verify_bundle(Path(folder))


if __name__ == '__main__':
    unittest.main()
