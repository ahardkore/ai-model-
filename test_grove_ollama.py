import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import tarfile
import unittest
from unittest.mock import Mock, patch

import grove_ollama as runtime


def archive(entries):
    file = io.BytesIO()
    with tarfile.open(fileobj=file, mode='w:gz') as tar:
        for name, kind, content in entries:
            info = tarfile.TarInfo(name)
            if kind == 'file':
                info.mode, info.size = 0o755, len(content)
                tar.addfile(info, io.BytesIO(content))
            else:
                info.type, info.linkname = tarfile.SYMTYPE, content
                tar.addfile(info)
    return file.getvalue()


class GroveRuntime(unittest.TestCase):
    def setUp(self):
        import os
        environment = dict(os.environ); environment.pop('GROVE_OLLAMA_ROOT', None)
        self.environment = patch.dict(os.environ, environment, clear=True)
        self.environment.start(); self.addCleanup(self.environment.stop)

    def test_download_verified_then_published_and_reused(self):
        payload = archive([('bin/ollama', 'file', b'fake executable'), ('lib/link', 'link', '../bin/ollama')])
        digest = hashlib.sha256(payload).hexdigest()
        with TemporaryDirectory() as folder, patch.object(runtime.platform, 'system', return_value='Linux'), \
             patch.object(runtime.platform, 'machine', return_value='x86_64'), \
             patch.dict(runtime.ASSETS, {'x86_64':('amd64', len(payload), digest)}), \
             patch.object(runtime.shutil, 'disk_usage', return_value=Mock(free=20*1024**3)), \
             patch.object(runtime.urllib.request, 'urlopen', return_value=io.BytesIO(payload)) as download:
            target = runtime.install(folder)
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_bytes(), b'fake executable')
            self.assertTrue((target.parent.parent / 'lib/link').is_symlink())
            self.assertEqual(runtime.install(folder), target)
            download.assert_called_once()
            self.assertEqual(list((Path(folder)/'ollama-runtime').glob('.install-*')), [])

    def test_progress_is_atomic_and_tracks_phases(self):
        import chat_model_worker
        import json
        with TemporaryDirectory() as folder:
            path = Path(folder)/'progress.json'
            progress = chat_model_worker.Progress(path)
            with patch('chat_model_worker.time.monotonic', side_effect=[1.0, 1.1, 1.6, 1.7]):
                progress('downloading_runtime', 1, 100)
                self.assertEqual(json.loads(path.read_text())['completed'], 1)
                progress('downloading_runtime', 2, 100)
                self.assertEqual(json.loads(path.read_text())['completed'], 1)
                progress('downloading_runtime', 3, 100)
                self.assertEqual(json.loads(path.read_text())['completed'], 3)
                progress('verifying_runtime')
                self.assertEqual(json.loads(path.read_text()), {'phase':'verifying_runtime'})
            self.assertFalse(path.with_name('progress.tmp').exists())

    def test_checksum_failure_and_traversal_never_publish(self):
        payload = archive([('../escape', 'file', b'x')])
        with TemporaryDirectory() as folder:
            source = Path(folder)/'bad.tgz'
            source.write_bytes(payload)
            stage = Path(folder)/'stage'
            stage.mkdir()
            with self.assertRaisesRegex(ValueError, 'Unsafe'):
                runtime.extract_archive(source, stage)
            self.assertFalse((Path(folder)/'escape').exists())
            payload2 = archive([('lib/bad', 'link', '../../escape')])
            source.write_bytes(payload2)
            with self.assertRaisesRegex(ValueError, 'Unsafe'):
                runtime.extract_archive(source, stage)
        with TemporaryDirectory() as folder, patch.object(runtime.platform, 'system', return_value='Linux'), \
             patch.object(runtime.platform, 'machine', return_value='x86_64'), \
             patch.dict(runtime.ASSETS, {'x86_64':('amd64', len(payload), '0'*64)}), \
             patch.object(runtime.shutil, 'disk_usage', return_value=Mock(free=20*1024**3)), \
             patch.object(runtime.urllib.request, 'urlopen', return_value=io.BytesIO(payload)):
            with self.assertRaisesRegex(ValueError, 'checksum'):
                runtime.install(folder)
            self.assertFalse(runtime.binary(folder).exists())

    def test_worker_installs_starts_pulls_and_always_stops(self):
        import chat_model_worker
        with TemporaryDirectory() as folder:
            result = Path(folder)/'result.json'
            with patch('sys.argv', ['worker', str(result), folder, 'compact']), \
                 patch.object(chat_model_worker.grove_ollama, 'healthy', return_value=False), \
                 patch.object(chat_model_worker.grove_ollama, 'install') as install, \
                 patch.object(chat_model_worker.grove_ollama, 'ensure') as ensure, \
                 patch.object(chat_model_worker.grove_ollama, 'stop') as stop, \
                 patch.object(chat_model_worker, 'pull', return_value={'model':'compact'}) as pull:
                chat_model_worker.main()
                self.assertEqual(install.call_args.args[0], folder)
                self.assertTrue(callable(install.call_args.args[1]))
                self.assertEqual(install.call_args.kwargs, {'model_gib':1})
                ensure.assert_called_once_with(folder)
                self.assertEqual(pull.call_args.args[:2], ('compact', folder))
                self.assertTrue(callable(pull.call_args.args[2]))
                stop.assert_called_once()
                self.assertIn('compact', result.read_text())
            with patch('sys.argv', ['worker', str(result), folder, 'compact']), \
                 patch.object(chat_model_worker.grove_ollama, 'healthy', return_value=False), \
                 patch.object(chat_model_worker.grove_ollama, 'install', side_effect=ValueError('bad archive')), \
                 patch.object(chat_model_worker.grove_ollama, 'stop') as stop, \
                 patch.object(chat_model_worker, 'pull') as pull:
                chat_model_worker.main()
                stop.assert_called_once()
                pull.assert_not_called()
                self.assertIn('bad archive', result.read_text())

    def test_worker_uses_optional_model_disk_allowance(self):
        import chat_model_worker
        with TemporaryDirectory() as folder:
            result = Path(folder)/'result.json'
            for key, disk in (('dolphin3',6), ('qwen25_coder_05b',1), ('qwen25_coder_1_5b',2), ('qwen25_coder_3b',3), ('qwen25_coder_7b',6), ('qwen25_coder_14b',11), ('qwen3_coder_30b',23)):
                with self.subTest(key=key), patch('sys.argv', ['worker', str(result), folder, key]), \
                     patch.object(chat_model_worker.grove_ollama, 'healthy', return_value=False), \
                     patch.object(chat_model_worker.grove_ollama, 'install') as install, \
                     patch.object(chat_model_worker.grove_ollama, 'ensure') as ensure, \
                     patch.object(chat_model_worker.grove_ollama, 'stop') as stop, \
                     patch.object(chat_model_worker, 'pull', return_value={'model':key}) as pull:
                    chat_model_worker.main()
                    self.assertEqual(install.call_args.kwargs, {'model_gib':disk})
                    ensure.assert_called_once_with(folder); pull.assert_called_once(); stop.assert_called_once()
                    self.assertEqual(pull.call_args.args[0], key)
                    self.assertIn(key, result.read_text())

    def test_ensure_reuses_existing_and_starts_private_runtime(self):
        with TemporaryDirectory() as folder, patch.object(runtime, 'healthy', return_value=True), patch.object(runtime.subprocess, 'Popen') as spawn:
            runtime.ensure(folder)
            spawn.assert_not_called()
        with TemporaryDirectory() as folder:
            exe = runtime.binary(folder)
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'fake')
            exe.chmod(0o755)
            process = Mock()
            process.poll.return_value = None
            with patch.object(runtime, 'healthy', side_effect=[False, True]), patch.object(runtime.subprocess, 'Popen', return_value=process) as spawn:
                try:
                    runtime.ensure(folder)
                    args, kwargs = spawn.call_args
                    self.assertEqual(args[0][-2:], [str(exe), 'serve'])
                    self.assertTrue(args[0][1].endswith('ollama_launcher.py'))
                    self.assertNotIn('preexec_fn', kwargs)
                    self.assertEqual(kwargs['env']['OLLAMA_HOST'], '127.0.0.1:11434')
                    self.assertEqual(kwargs['env']['OLLAMA_MODELS'], str(Path(folder)/'ollama-models'))
                finally:
                    runtime.stop()
                process.terminate.assert_called_once()

    def test_ensure_reports_launcher_error_when_runtime_exits_early(self):
        import tempfile
        with TemporaryDirectory() as folder, tempfile.TemporaryFile() as log:
            exe = runtime.binary(folder)
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'fake')
            exe.chmod(0o755)
            log.write(b'Error: listen tcp 127.0.0.1:11434: address already in use')
            process = Mock()
            process.poll.return_value = 1
            with patch.object(runtime.tempfile, 'TemporaryFile', return_value=log), \
                    patch.object(runtime, 'healthy', return_value=False), \
                    patch.object(runtime.subprocess, 'Popen', return_value=process), \
                    patch.object(runtime.time, 'monotonic', side_effect=[0, 1]), \
                    patch.object(runtime, 'stop') as stop:
                with self.assertRaises(ValueError) as raised:
                    runtime.ensure(folder)
            message = str(raised.exception)
            self.assertIn('port 11434 may be in use', message)
            self.assertIn('launcher exit code 1', message)
            self.assertIn('address already in use', message)
            stop.assert_not_called()

    def test_ensure_timeout_keeps_launcher_output(self):
        import tempfile
        with TemporaryDirectory() as folder, tempfile.TemporaryFile() as log:
            exe = runtime.binary(folder)
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'fake')
            exe.chmod(0o755)
            log.write(b'Ollama is still starting')
            process = Mock()
            process.poll.return_value = None
            with patch.object(runtime.tempfile, 'TemporaryFile', return_value=log), \
                    patch.object(runtime, 'healthy', return_value=False), \
                    patch.object(runtime.subprocess, 'Popen', return_value=process), \
                    patch.object(runtime.time, 'monotonic', side_effect=[0, 100]), \
                    patch.object(runtime, 'stop') as stop:
                with self.assertRaises(ValueError) as raised:
                    runtime.ensure(folder)
            self.assertIn('did not become ready', str(raised.exception))
            self.assertIn('Ollama is still starting', str(raised.exception))
            stop.assert_called_once_with()

    def test_external_storage_is_explicit_and_runtime_and_models_share_it(self):
        import os
        with TemporaryDirectory() as folder, TemporaryDirectory() as external:
            root, drive = Path(folder), Path(external)
            with patch.dict(os.environ, {'GROVE_OLLAMA_ROOT':external}):
                self.assertEqual(runtime.storage_root(root), drive)
                self.assertEqual(runtime.binary(root), drive/'ollama-runtime'/runtime.VERSION/'bin'/'ollama')
                self.assertEqual(runtime.model_directory(root), drive/'ollama-models')
                exe = runtime.binary(root); exe.parent.mkdir(parents=True); exe.write_text('fake'); exe.chmod(0o700)
                process = Mock(); process.poll.return_value = None
                with patch.object(runtime, 'healthy', side_effect=[False, True]), patch.object(runtime.subprocess, 'Popen', return_value=process) as spawn:
                    try:
                        runtime.ensure(root)
                        self.assertEqual(spawn.call_args.kwargs['env']['OLLAMA_MODELS'], str(drive/'ollama-models'))
                        self.assertTrue((drive/'ollama-models').is_dir())
                        self.assertTrue((root/'.ollama-start.lock').exists())
                    finally:
                        runtime.stop()
            for value in ('', 'relative/path', str(drive/'missing'), str(drive/'file')):
                (drive/'file').touch()
                with self.subTest(value=value), patch.dict(os.environ, {'GROVE_OLLAMA_ROOT':value}), self.assertRaisesRegex(ValueError, 'GROVE_OLLAMA_ROOT'):
                    runtime.storage_root(root)
            with patch.dict(os.environ, {'GROVE_OLLAMA_ROOT':external}), patch.object(runtime.os, 'access', return_value=False), self.assertRaisesRegex(ValueError, 'not writable'):
                runtime.storage_root(root)

    def test_disk_allowance_applies_to_new_runtime_and_existing_runtime(self):
        import os
        with TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
             patch.object(runtime.platform, 'system', return_value='Linux'), patch.object(runtime.platform, 'machine', return_value='x86_64'), \
             patch.object(runtime.shutil, 'disk_usage', return_value=Mock(free=20*1024**3)):
            with self.assertRaisesRegex(ValueError, '24 GiB'):
                runtime.install(folder, model_gib=11)
            target = runtime.binary(folder); target.parent.mkdir(parents=True); target.write_text('fake'); target.chmod(0o700)
            self.assertEqual(runtime.install(folder, model_gib=11), target)
            with patch.object(runtime.shutil, 'disk_usage', return_value=Mock(free=10*1024**3)), self.assertRaisesRegex(ValueError, '11 GiB'):
                runtime.install(folder, model_gib=11)

    def test_existing_service_skips_managed_install_and_external_path_validation(self):
        import chat_model_worker
        import os
        with TemporaryDirectory() as folder:
            result = Path(folder)/'result.json'
            with patch.dict(os.environ, {'GROVE_OLLAMA_ROOT':'/missing/grove-volume'}), \
                 patch('sys.argv', ['worker', str(result), folder, 'large']), \
                 patch.object(chat_model_worker.grove_ollama, 'healthy', return_value=True), \
                 patch.object(chat_model_worker.grove_ollama, 'install') as install, \
                 patch.object(chat_model_worker.grove_ollama, 'ensure') as ensure, \
                 patch.object(chat_model_worker.grove_ollama, 'stop') as stop, \
                 patch.object(chat_model_worker, 'pull', return_value={'model':'large'}) as pull:
                chat_model_worker.main()
            install.assert_not_called(); ensure.assert_called_once_with(folder); pull.assert_called_once(); stop.assert_called_once()


if __name__ == '__main__':
    unittest.main()
