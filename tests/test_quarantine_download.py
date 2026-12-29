"""Governed quarantine downloads: approval gate, SSRF transport, size cap,
hash/manifest, ClamAV verdicts, dashboard flow."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import audit_trail
import quarantine_download
import web_access
from dashboard_coding import handle_coding


class FakeResponse:
    def __init__(self, status=200, body=b'', headers=None):
        self.status = status
        self._body = io.BytesIO(body)
        self._headers = {k.lower(): v for k, v in (headers or {}).items()}

    def getheader(self, name, default=None):
        return self._headers.get(name.lower(), default)

    def read(self, amount=-1):
        return self._body.read(amount)


class FakeConnection:
    queue = []
    seen = []

    def __init__(self, host, timeout=30):
        self.host = host
        self.sock = None

    def request(self, method, path, headers=None):
        FakeConnection.seen.append((self.host, path))

    def getresponse(self):
        return FakeConnection.queue.pop(0)

    def close(self):
        pass


class QuarantineDownloadTests(unittest.TestCase):
    def setUp(self):
        FakeConnection.queue = []
        FakeConnection.seen = []
        self.patches = [
            patch.object(quarantine_download, 'HTTPSConnection', FakeConnection),
            patch.object(web_access, 'resolve_public', return_value=['93.184.216.34']),
            patch('shutil.which', return_value=None),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'q'

    def queue_ok(self, body=b'PAYLOAD', content_type='application/octet-stream'):
        FakeConnection.queue.append(FakeResponse(200, body, {'Content-Type': content_type}))

    def scanner_script(self, exit_code):
        script = Path(self.temp.name) / f'clam-{exit_code}.sh'
        script.write_text(f'#!/bin/sh\nexit {exit_code}\n')
        script.chmod(0o755)
        return str(script)

    def test_requires_owner_approval_before_any_network(self):
        with self.assertRaisesRegex(ValueError, 'explicit owner approval'):
            quarantine_download.download('https://example.com/setup.exe', self.root)
        self.assertEqual(FakeConnection.seen, [])

    def test_downloads_to_quarantine_with_manifest_and_hash(self):
        body = b'MZ-fake-installer-bytes' * 40
        self.queue_ok(body, 'application/x-msdownload')
        record = quarantine_download.download(
            'https://example.com/files/setup.exe', self.root, approved_by_owner=True)
        self.assertEqual(record['name'], 'setup.exe')
        self.assertEqual(record['size'], len(body))
        self.assertEqual(record['sha256'], hashlib.sha256(body).hexdigest())
        self.assertEqual(record['verdict'], 'unavailable')  # no scanner patched in
        landed = self.root / 'setup.exe'
        self.assertEqual(landed.read_bytes(), body)
        self.assertEqual(stat.S_IMODE(landed.stat().st_mode), 0o600)
        manifest = [json.loads(line) for line in
                    (self.root / 'manifest.jsonl').read_text().splitlines()]
        self.assertEqual(manifest[-1]['sha256'], record['sha256'])
        self.assertIsNone(manifest[-1]['prev'])
        self.assertTrue(audit_trail.verify_records(manifest))
        listed = quarantine_download.list_quarantine(self.root)
        self.assertEqual(listed['count'], 1)
        self.assertEqual(listed['files'][0]['name'], 'setup.exe')
        self.assertEqual(listed['files'][0]['sha256'], record['sha256'])

    def test_clean_scan_recorded(self):
        self.queue_ok(b'clean-bytes')
        with patch('shutil.which', return_value=self.scanner_script(0)):
            record = quarantine_download.download(
                'https://example.com/tool.bin', self.root, approved_by_owner=True)
        self.assertEqual(record['verdict'], 'clean')
        self.assertTrue((self.root / 'tool.bin').is_file())

    def test_infected_moved_to_rejected_and_raises(self):
        self.queue_ok(b'evil-bytes')
        with patch('shutil.which', return_value=self.scanner_script(1)):
            with self.assertRaisesRegex(ValueError, 'flagged infected'):
                quarantine_download.download(
                    'https://example.com/sample.exe', self.root, approved_by_owner=True)
        self.assertFalse((self.root / 'sample.exe').exists())
        self.assertTrue((self.root / 'rejected' / 'sample.exe').is_file())
        manifest = [json.loads(line) for line in
                    (self.root / 'manifest.jsonl').read_text().splitlines()]
        self.assertEqual(manifest[-1]['verdict'], 'infected')
        self.assertEqual(quarantine_download.list_quarantine(self.root)['count'], 0)

    def test_size_cap_aborts_and_cleans_partial(self):
        self.queue_ok(b'x' * 4096)
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            quarantine_download.download(
                'https://example.com/big.bin', self.root,
                approved_by_owner=True, max_bytes=1024)
        self.assertEqual([p.name for p in self.root.iterdir()], [])

    def test_redirect_followed_and_revalidated(self):
        FakeConnection.queue.append(FakeResponse(302, b'', {'Location': 'https://cdn.example.com/files/tool.bin'}))
        self.queue_ok(b'redirected')
        record = quarantine_download.download(
            'https://example.com/go', self.root, approved_by_owner=True)
        self.assertEqual(record['name'], 'tool.bin')
        self.assertTrue(record['final_url'].endswith('/files/tool.bin'))

    def test_redirect_to_private_address_rejected(self):
        FakeConnection.queue.append(FakeResponse(302, b'', {'Location': 'https://127.0.0.1/evil'}))
        with self.assertRaises(ValueError):
            quarantine_download.download(
                'https://example.com/go', self.root, approved_by_owner=True)
        self.assertEqual(quarantine_download.list_quarantine(self.root)['count'], 0)

    def test_traversal_name_sanitized_inside_root(self):
        self.queue_ok(b'x')
        record = quarantine_download.download(
            'https://example.com/%2e%2e%2fetc%2ftool.bin', self.root, approved_by_owner=True)
        self.assertNotIn('/', record['name'])
        self.assertEqual((self.root / record['name']).resolve().parent, self.root.resolve())

    def test_non_https_and_credential_urls_rejected(self):
        for url in ('http://example.com/setup.exe', 'https://user:pass@example.com/setup.exe'):
            with self.assertRaises(ValueError, msg=url):
                quarantine_download.download(url, self.root, approved_by_owner=True)
        self.assertEqual(FakeConnection.seen, [])

    def test_dashboard_flow(self):
        self.queue_ok(b'dashboard-bytes')
        workspace = SimpleNamespace(root=self.temp.name)
        bot = SimpleNamespace(cfg={})
        record = handle_coding(
            {'session': 'dl-test', 'action': 'downloadQuarantine',
             'url': 'https://example.com/setup.exe'},
            code_workspace=workspace, bot=bot, preview=False)
        self.assertEqual(record['name'], 'setup.exe')
        self.assertEqual(record['path'], '.grove-quarantine/setup.exe')
        landed = Path(self.temp.name) / '.grove-quarantine' / 'setup.exe'
        self.assertEqual(landed.read_bytes(), b'dashboard-bytes')
        listed = handle_coding(
            {'session': 'dl-test', 'action': 'quarantineList'},
            code_workspace=workspace, bot=bot, preview=False)
        self.assertEqual(listed['count'], 1)
        self.assertEqual(os.path.basename(listed['files'][0]['name']), 'setup.exe')


if __name__ == '__main__':
    unittest.main()
