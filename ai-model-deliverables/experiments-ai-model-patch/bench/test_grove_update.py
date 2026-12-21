import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

import grove_update as gu


def make_archive(version, files=None, extra=None):
    """A release tarball: dashboard.py plus any extra members."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as tar:
        members = {'dashboard.py': f'# grove {version}\n'.encode(), 'chat.html': b'<html></html>'}
        members.update(files or {})
        for name, body in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        for info, body in extra or []:
            tar.addfile(info, io.BytesIO(body) if body is not None else None)
    return buffer.getvalue()


class Server:
    """Stands in for the update host: serves a manifest and archives by URL."""

    def __init__(self):
        self.routes = {}

    def publish(self, version, archive=None, sha=None, size=None):
        archive = archive if archive is not None else make_archive(version)
        url = f'https://updates.example/grove-{version}.tar.gz'
        self.routes[url] = archive
        self.routes['https://updates.example/latest.json'] = json.dumps(dict(
            version=version, url=url, sha256=sha or hashlib.sha256(archive).hexdigest(),
            size=size if size is not None else len(archive))).encode()
        return url

    def opener(self, url, timeout=None):
        if url not in self.routes:
            raise OSError(f'no route {url}')
        return io.BytesIO(self.routes[url])


MANIFEST = 'https://updates.example/latest.json'


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'grove'
        (self.root / 'data').mkdir(parents=True)
        (self.root / 'data' / 'settings.json').write_text('{"keep": true}')
        self.server = Server()

    def tearDown(self):
        self.tmp.cleanup()

    def updater(self):
        return gu.Updater(self.root, MANIFEST, opener=self.server.opener)

    def approve(self):
        # The owner approves the version the manifest offers at that moment.
        return self.updater().check()[1]['version']

    def test_approval_is_for_one_version_only(self):
        self.server.publish('1.0.0')
        self.updater().install(approved_version=self.approve())
        self.server.publish('1.0.1')
        with self.assertRaises(gu.ConsentRequired):
            self.updater().install(approved_version='1.0.0')
        with self.assertRaises(gu.ConsentRequired):
            self.updater().install()
        self.assertEqual(self.updater().install(approved_version='1.0.1')['version'], '1.0.1')

    def test_check_reports_a_newer_release(self):
        self.server.publish('1.0.0')
        result, _ = self.updater().check()
        self.assertTrue(result['newer'])
        self.assertEqual(result['available'], '1.0.0')

    def test_install_needs_approval(self):
        self.server.publish('1.0.0')
        with self.assertRaises(gu.ConsentRequired):
            self.updater().install()
        self.assertFalse((self.root / 'versions').exists())

    def test_install_links_current_and_data(self):
        self.server.publish('1.0.0')
        result = self.updater().install(approved_version=self.approve())
        self.assertEqual(result['status'], 'installed')
        self.assertEqual(Path(os.path.realpath(self.root / 'current')).name, '1.0.0')
        self.assertTrue((self.root / 'current' / 'dashboard.py').exists())
        self.assertEqual((self.root / 'current' / 'settings.json').read_text(), '{"keep": true}')

    def test_second_update_keeps_user_data_and_previous_version(self):
        self.server.publish('1.0.0')
        self.updater().install(approved_version=self.approve())
        (self.root / 'data' / 'assistant.db').write_bytes(b'memory')
        self.server.publish('1.1.0')
        result = self.updater().install(approved_version=self.approve())
        self.assertEqual(result['previous'], '1.0.0')
        self.assertEqual(Path(os.path.realpath(self.root / 'current')).name, '1.1.0')
        self.assertEqual((self.root / 'data' / 'settings.json').read_text(), '{"keep": true}')
        self.assertEqual((self.root / 'current' / 'assistant.db').read_bytes(), b'memory')
        self.assertTrue((self.root / 'versions' / '1.0.0' / 'dashboard.py').exists())

    def test_up_to_date_does_nothing(self):
        self.server.publish('1.0.0')
        self.updater().install(approved_version=self.approve())
        self.assertEqual(self.updater().install(approved_version=self.approve())['status'], 'up-to-date')

    def test_checksum_mismatch_installs_nothing(self):
        self.server.publish('1.0.0', sha='0' * 64)
        with self.assertRaises(gu.UpdateError):
            self.updater().install(approved_version=self.approve())
        self.assertFalse((self.root / 'versions' / '1.0.0').exists())
        self.assertFalse((self.root / 'current').exists())

    def test_size_mismatch_installs_nothing(self):
        self.server.publish('1.0.0', size=3)
        with self.assertRaises(gu.UpdateError):
            self.updater().install(approved_version=self.approve())

    def test_path_traversal_is_refused(self):
        evil = make_archive('1.0.0', files={'../escape.py': b'x'})
        self.server.publish('1.0.0', archive=evil)
        with self.assertRaises(gu.UpdateError):
            self.updater().install(approved_version=self.approve())
        self.assertFalse((self.root / 'versions').joinpath('escape.py').exists())
        self.assertFalse((self.root / 'escape.py').exists())

    def test_symlink_member_is_refused(self):
        info = tarfile.TarInfo('link.py')
        info.type = tarfile.SYMTYPE
        info.linkname = '/etc/passwd'
        archive = make_archive('1.0.0', extra=[(info, None)])
        self.server.publish('1.0.0', archive=archive)
        with self.assertRaises(gu.UpdateError):
            self.updater().install(approved_version=self.approve())

    def test_http_manifest_is_refused_by_default(self):
        self.server.publish('1.0.0')
        updater = gu.Updater(self.root, 'http://updates.example/latest.json', opener=self.server.opener)
        with self.assertRaises(gu.UpdateError):
            updater.check()

    def test_rollback_returns_to_previous_version(self):
        self.server.publish('1.0.0')
        self.updater().install(approved_version=self.approve())
        self.server.publish('1.1.0')
        self.updater().install(approved_version=self.approve())
        result = self.updater().rollback()
        self.assertEqual(result['version'], '1.0.0')
        self.assertEqual(Path(os.path.realpath(self.root / 'current')).name, '1.0.0')
        self.assertEqual(self.updater().status()['previous'], '1.1.0')

    def test_rollback_without_previous_is_refused(self):
        with self.assertRaises(gu.UpdateError):
            self.updater().rollback()

    def test_log_records_installs(self):
        self.server.publish('1.0.0')
        self.updater().install(approved_version=self.approve())
        lines = (self.root / 'updates' / 'updates.log').read_text().splitlines()
        self.assertTrue(any(json.loads(line)['event'] == 'install' for line in lines))


if __name__ == '__main__':
    unittest.main()
