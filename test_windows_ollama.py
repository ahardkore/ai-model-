import hashlib
import io
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import windows_ollama as runtime


def archive(entries):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w') as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return result.getvalue()


class WindowsRuntimePreparation(unittest.TestCase):
    def test_verified_install_and_idempotence(self):
        data = archive([('ollama.exe', b'not a real executable'), ('lib/a.dll', b'library')])
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.platform, 'system', return_value='Windows'), \
             patch.object(runtime.platform, 'machine', return_value='AMD64'), \
             patch.dict(runtime.ASSETS, {'AMD64': ('amd64', len(data), digest)}), \
             patch.object(runtime.shutil, 'disk_usage') as disk, \
             patch.object(runtime.urllib.request, 'urlopen', return_value=io.BytesIO(data)) as download:
            disk.return_value.free = runtime.MIN_FREE
            events = []
            result = runtime.install(tmp, lambda *args: events.append(args))
            self.assertEqual(result.read_bytes(), b'not a real executable')
            self.assertEqual((result.parent / 'lib/a.dll').read_bytes(), b'library')
            self.assertEqual(events[-1], ('extracting_runtime',))
            self.assertEqual(runtime.install(tmp), result)
            download.assert_called_once()

    def test_bad_checksum_does_not_publish_runtime(self):
        data = archive([('ollama.exe', b'bad')])
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.platform, 'system', return_value='Windows'), \
             patch.object(runtime.platform, 'machine', return_value='AMD64'), \
             patch.dict(runtime.ASSETS, {'AMD64': ('amd64', len(data), '0' * 64)}), \
             patch.object(runtime.shutil, 'disk_usage') as disk, \
             patch.object(runtime.urllib.request, 'urlopen', return_value=io.BytesIO(data)):
            disk.return_value.free = runtime.MIN_FREE
            with self.assertRaisesRegex(ValueError, 'checksum'):
                runtime.install(tmp)
            self.assertFalse(runtime.binary(tmp).exists())
            self.assertEqual(list(runtime.binary(tmp).parent.parent.glob('.install-*')), [])

    def test_rejects_unsafe_zip_paths(self):
        names = ['../outside', '/absolute', 'C:/evil', 'dir/../evil', 'dir\\..\\evil',
                 'file:stream', 'CON.txt', 'folder/trailing.', 'folder/name ', '//server/share/file']
        with tempfile.TemporaryDirectory() as tmp:
            for name in names:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    runtime.extract_archive(io.BytesIO(archive([(name, b'x')])), tmp)
            self.assertFalse((Path(tmp).parent / 'outside').exists())

    def test_rejects_duplicate_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises((ValueError, FileExistsError)):
                runtime.extract_archive(io.BytesIO(archive([('a', b'x'), ('A', b'y')])), tmp)
        link = zipfile.ZipInfo('link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, 'Unsupported'):
            runtime.extract_archive(io.BytesIO(archive([(link, b'../outside')])), tmp)


if __name__ == '__main__':
    unittest.main()
