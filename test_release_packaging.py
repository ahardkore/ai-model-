"""Checks that dynamically executed programs make it into release archives."""
import importlib.util
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('grove_release_builder', ROOT / 'ai-model-deliverables/packaging/build_release.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class ReleasePackaging(unittest.TestCase):
    def test_archive_contains_worker_closure_but_no_user_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive, _ = builder.build(ROOT, '1.2.3', tmp)
            with tarfile.open(archive) as tar:
                names = set(tar.getnames())
            required = {name + '.py' for name in builder.ENTRY_POINTS}
            self.assertTrue(required <= names, required - names)
            self.assertIn('windows_support.py', names)
            self.assertIn('dashboard.html', names)
            for name in ('settings.json', 'assistant.db', 'packs.db', 'grove-data', 'models', 'data'):
                self.assertFalse(any(item == name or item.startswith(name + '/') for item in names), name)

    def test_missing_worker_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SystemExit, 'missing entry points'):
                builder.release_files(Path(tmp))


if __name__ == '__main__':
    unittest.main()
