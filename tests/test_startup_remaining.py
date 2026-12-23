"""Stable-only caching and immutable snapshot regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from static_page import StaticPage
import hardware

class RemainingStartup(unittest.TestCase):
    def test_versioned_snapshot_does_not_change_when_disk_changes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'asset.js'
            path.write_bytes(b'old')
            page = StaticPage(path, data=b'old', immutable=True)
            _, headers, body = page.response()
            path.write_bytes(b'new')
            self.assertEqual(page.response()[2], b'old')
            self.assertIn('private', headers['Cache-Control'])
            self.assertIn('immutable', headers['Cache-Control'])
            self.assertEqual(page.response(match=headers['ETag'])[0], 304)

    def test_only_stable_hardware_identity_is_cached(self):
        hardware.identity.cache_clear()
        try:
            with patch.object(Path, 'read_text', return_value='test board\0') as read:
                self.assertEqual(hardware.identity(), hardware.identity())
                read.assert_called_once()
            with patch('hardware.effective_memory', side_effect=[{'MemAvailable':100}, {'MemAvailable':200}]):
                self.assertEqual(hardware.report()['memory_mib']['MemAvailable'],100)
                self.assertEqual(hardware.report()['memory_mib']['MemAvailable'],200)
        finally:
            hardware.identity.cache_clear()
