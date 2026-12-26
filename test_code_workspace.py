import json
import os
import struct
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from zipfile import ZipFile, ZIP_DEFLATED
from unittest.mock import patch

import dashboard
import code_runner
import code_inspection
from assistant import Assistant
from code_workspace import CodeWorkspace, MAX_FILE


class CodingWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'projects'
        self.root.mkdir()
        self.space = CodeWorkspace(str(self.root))
        self.addCleanup(self.space.close)

    def test_create_review_apply_and_stale(self):
        self.assertIsNone(self.space.read('app/index.html'))
        draft = self.space.propose('a', 'app/index.html', None, '<h1>Hello</h1>\n')
        self.assertFalse((self.root / 'app').exists())
        self.assertIn('+<h1>Hello</h1>', draft['diff'])
        with self.assertRaises(ValueError):
            self.space.apply('b', draft['proposal'])
        self.space.apply('a', draft['proposal'])
        path = self.root / 'app/index.html'
        self.assertEqual(path.read_text(), '<h1>Hello</h1>\n')
        with self.assertRaises(ValueError):
            self.space.apply('a', draft['proposal'])
        path.chmod(0o755)
        before = self.space.read('app/index.html')
        draft = self.space.propose('a', 'app/index.html', before, 'next\n')
        path.write_text('external change')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.space.apply('a', draft['proposal'])
        self.assertEqual(path.read_text(), 'external change')
        self.space.discard('a', draft['proposal'])
        draft = self.space.propose('a', 'app/index.html', 'external change', 'updated')
        self.space.apply('a', draft['proposal'])
        self.assertEqual(path.stat().st_mode & 0o777, 0o755)

    def test_revise_requires_fresh_approval_and_preserves_old_on_error(self):
        path = self.root / 'app.py'
        path.write_text('print("old")\n')
        draft = self.space.propose('a', 'app.py', path.read_text(), 'def broken(:\n')
        with self.assertRaises(ValueError):
            self.space.revise('b', draft['proposal'], 'print("stolen")\n')
        with self.assertRaisesRegex(ValueError, 'unchanged'):
            self.space.revise('a', draft['proposal'], path.read_text())
        self.assertEqual(path.read_text(), 'print("old")\n')
        revised = self.space.revise('a', draft['proposal'], 'print("fixed")\n')
        self.assertIn('syntax OK', revised['check'])
        self.assertIn('+print("fixed")', revised['diff'])
        self.assertNotEqual(draft['proposal'], revised['proposal'])
        with self.assertRaisesRegex(ValueError, 'expired'):
            self.space.apply('a', draft['proposal'])
        with self.assertRaisesRegex(ValueError, '128 KiB'):
            self.space.revise('a', revised['proposal'], 'x' * (MAX_FILE + 1))
        self.assertEqual(path.read_text(), 'print("old")\n')
        path.write_text('concurrent change')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.space.revise('a', revised['proposal'], 'another')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.space.apply('a', revised['proposal'])
        self.space.discard('a', revised['proposal'])
        self.assertEqual(path.read_text(), 'concurrent change')

    def test_draft_snapshot_validates_session_staleness_and_duplicates(self):
        (self.root / 'existing.py').write_text('old')
        first = self.space.propose('a', 'existing.py', 'old', 'new')
        second = self.space.propose('a', 'sub/test_app.py', None, 'test')
        tokens = [first['proposal'], second['proposal']]
        self.assertEqual(self.space.draft_changes('a', tokens), {'existing.py': ('old', 'new'), 'sub/test_app.py': (None, 'test')})
        for session, invalid in [('b', tokens), ('a', []), ('a', [tokens[0], tokens[0]]), ('a', [None])]:
            with self.subTest(invalid=invalid, session=session), self.assertRaises(ValueError):
                self.space.draft_changes(session, invalid)
        (self.root / 'existing.py').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.space.draft_changes('a', tokens)
        self.assertEqual((self.root / 'existing.py').read_text(), 'changed')
        self.assertFalse((self.root / 'sub').exists())

    def test_recover_known_drafts_only_and_preserve_expiry(self):
        path = self.root / 'app.py'
        path.write_text('old')
        with patch('code_workspace.time.monotonic', return_value=100):
            first = self.space.propose('a', 'app.py', 'old', 'new')
            second = self.space.propose('a', 'other.py', None, 'other')
        tokens = [first['proposal'], second['proposal']]
        with patch('code_workspace.time.monotonic', return_value=101):
            self.assertEqual(self.space.recover_proposals('b', tokens), {'proposals': [], 'unavailable': 2})
            self.space.discard('a', second['proposal'])
            path.write_text('externally changed')
            recovered = self.space.recover_proposals('a', tokens)
            self.assertEqual(recovered['unavailable'], 1)
            self.assertEqual(len(recovered['proposals']), 1)
            self.assertEqual(recovered['proposals'][0]['content'], 'new')
            self.assertTrue(recovered['proposals'][0]['stale'])
            self.assertEqual(path.read_text(), 'externally changed')
        # Recovery does not extend the original 15-minute lifetime.
        with patch('code_workspace.time.monotonic', return_value=1001):
            self.assertEqual(self.space.recover_proposals('a', [first['proposal']]), {'proposals': [], 'unavailable': 1})
        for invalid in ([], [tokens[0], tokens[0]], [None], ['x' * 129], ['x'] * 9):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.space.recover_proposals('a', invalid)

    def test_paths_symlinks_hardlinks_and_binary_rejected(self):
        outside = Path(self.tmp.name) / 'outside'
        outside.mkdir()
        target = outside / 'target'
        target.write_text('private')
        (self.root / 'escape').symlink_to(outside, target_is_directory=True)
        (self.root / 'link').symlink_to(target)
        os.link(target, self.root / 'hard')
        for path in ('../outside/target', '/etc/passwd', '.git/config', 'a//b', 'a/../b', 'a\\b', 'x\nfile', 'escape/target', 'link', 'hard'):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                self.space.read(path)
        (self.root / 'binary').write_bytes(b'\xff')
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            self.space.read('binary')
        (self.root / 'big').write_bytes(b'x' * (MAX_FILE + 1))
        with self.assertRaisesRegex(ValueError, 'too large'):
            self.space.read('big')
        self.assertEqual(target.read_text(), 'private')

    def test_symlink_substitution_after_review_and_expiry(self):
        draft = self.space.propose('a', 'app/file.txt', None, 'hello')
        outside = Path(self.tmp.name) / 'outside'
        outside.mkdir()
        (self.root / 'app').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            self.space.apply('a', draft['proposal'])
        self.assertFalse((outside / 'file.txt').exists())
        with patch('code_workspace.time.monotonic', return_value=10):
            draft = self.space.propose('a', 'other', None, 'new')
        with patch('code_workspace.time.monotonic', return_value=911):
            with self.assertRaisesRegex(ValueError, 'expired'):
                self.space.apply('a', draft['proposal'])
        self.assertFalse((self.root / 'other').exists())

    def test_inspect_python_is_static_and_source_is_opt_in(self):
        marker = self.root / 'executed'
        script = 'import os\nfrom pathlib import Path\nPath(%r).write_text("ran")\nclass Demo:\n def run(self): return 1\n' % str(marker)
        (self.root / 'app.py').write_text(script)
        report = self.space.inspect('app.py')
        self.assertEqual(report['format'], 'UTF-8 text')
        self.assertEqual(report['python']['imports'], ['os', 'pathlib'])
        self.assertEqual([d['name'] for d in report['python']['definitions']], ['Demo', 'run'])
        self.assertNotIn('source_excerpt', report)
        self.assertNotIn('readable_strings', report)
        self.assertFalse(marker.exists())
        report = self.space.inspect('app.py', include_source=True)
        self.assertEqual(report['source_excerpt'], script)
        self.assertFalse(report['source_excerpt_truncated'])
        self.assertFalse(marker.exists())
        (self.root / 'huge.py').write_bytes(b'#' + b'x' * code_inspection.SAMPLE_LIMIT + b'\n')
        report = self.space.inspect('huge.py', include_source=True)
        self.assertTrue(report['sample_truncated'])
        self.assertTrue(report['source_excerpt_truncated'])
        self.assertLessEqual(len(report['source_excerpt'].encode()), code_inspection.SOURCE_LIMIT)
        self.assertIn('not parsed', report['python']['note'])

    def test_inspect_binary_headers_strings_and_boundaries(self):
        payload = b'\x7fELF' + bytes([2, 1]) + b'\0' * 10 + struct.pack('<HH', 3, 62) + b'\0' + b'SECRET-EXAMPLE-STRING' + b'\0'
        (self.root / 'program').write_bytes(payload)
        report = self.space.inspect('program')
        self.assertEqual(report['format'], 'ELF executable or object')
        self.assertEqual(report['elf']['machine_code'], 62)
        self.assertNotIn('readable_strings', report)
        report = self.space.inspect('program', include_strings=True, include_source=True)
        self.assertIn('SECRET-EXAMPLE-STRING', report['readable_strings'])
        self.assertNotIn('source_excerpt', report)
        self.assertIn('not included', report['source_note'])
        outside = Path(self.tmp.name) / 'outside'
        outside.write_text('private')
        (self.root / 'link').symlink_to(outside)
        os.link(outside, self.root / 'hard')
        os.mkfifo(self.root / 'fifo')
        for name in ('../outside', 'link', 'hard', 'fifo', '.secret'):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                self.space.inspect(name)
        with self.assertRaises(ValueError):
            self.space.inspect('program', include_strings='false')
        (self.root / 'long.bin').write_bytes(b'\0' * (code_inspection.SAMPLE_LIMIT + 1) + b'OUTSIDE-SAMPLE-SECRET')
        report = self.space.inspect('long.bin', include_strings=True)
        self.assertTrue(report['sample_truncated'])
        self.assertNotIn('OUTSIDE-SAMPLE-SECRET', report['readable_strings'])

    def test_inspection_rejects_file_changed_during_read(self):
        path = self.root / 'app.py'
        path.write_text('old')
        def changing_inspection(stream, name, strings, source):
            path.write_text('new, longer data')
            return {'path': name}
        with patch('code_inspection.inspect', side_effect=changing_inspection):
            with self.assertRaisesRegex(ValueError, 'changed during inspection'):
                self.space.inspect('app.py')


    def test_elf_section_listing_is_bounded_and_static(self):
        header = bytearray(64)
        header[:6] = b'\x7fELF\x02\x01'
        struct.pack_into('<HH', header, 16, 2, 62)
        struct.pack_into('<Q', header, 40, 64)
        struct.pack_into('<HHH', header, 58, 64, 3, 1)
        table = bytearray(3 * 64)
        names = b'\x00.shstrtab\x00.text\x00'
        struct.pack_into('<II', table, 64, 1, 3)
        struct.pack_into('<QQ', table, 64 + 24, 64 + len(table), len(names))
        struct.pack_into('<II', table, 128, 11, 1)
        struct.pack_into('<QQ', table, 128 + 24, 0, 42)
        (self.root / 'app.bin').write_bytes(header + table + names)
        report = self.space.inspect('app.bin')
        sections = report['elf']['section_table']
        self.assertEqual(sections['section_count'], 3)
        self.assertEqual([item['name'] for item in sections['sections']], ['', '.shstrtab', '.text'])
        self.assertEqual(sections['sections'][-1]['size_bytes'], 42)
        struct.pack_into('<H', header, 60, 3000)
        (self.root / 'bad.bin').write_bytes(header + table + names)
        self.assertIn('oversized', self.space.inspect('bad.bin')['elf']['section_table']['error'])

    def test_zip_inspection_only_reads_bounded_directory(self):
        path = self.root / 'archive.zip'
        with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
            archive.writestr('src/main.py', b'x' * 100000)
            archive.writestr('../outside.txt', 'not extracted')
        report = self.space.inspect('archive.zip')
        self.assertEqual(report['format'], 'ZIP archive')
        self.assertEqual(report['archive']['entry_count'], 2)
        self.assertEqual(report['archive']['entries'][1]['name'], '../outside.txt')
        self.assertFalse((Path(self.tmp.name) / 'outside.txt').exists())
        data = bytearray(path.read_bytes())
        at = data.rfind(b'PK\x05\x06')
        struct.pack_into('<HH', data, at+8, 5001, 5001)
        (self.root / 'too-many.zip').write_bytes(data)
        self.assertIn('exceeds', self.space.inspect('too-many.zip')['archive']['error'])
        data = bytearray(path.read_bytes())
        at = data.rfind(b'PK\x05\x06')
        struct.pack_into('<I', data, at+12, code_inspection.ZIP_DIRECTORY_LIMIT + 1)
        (self.root / 'large-directory.zip').write_bytes(data)
        self.assertIn('exceeds', self.space.inspect('large-directory.zip')['archive']['error'])
        (self.root / 'bad.zip').write_bytes(b'PK\x03\x04' + b'0' * 50)
        self.assertIn('error', self.space.inspect('bad.zip')['archive'])

    def test_model_explanation_uses_only_explicit_report(self):
        bot = Assistant({'models': {'local': 'ollama:coder'}, 'profiles': {}}, self.root / 'db')
        report = {'path': 'app.py', 'python': {'imports': ['os']}}
        with patch.object(bot, '_code_completion', return_value='A tentative explanation.') as complete:
            self.assertEqual(bot.explain_code_inspection('local', report, 'What does it do?'), 'A tentative explanation.')
        self.assertIn('untrusted data', complete.call_args.args[2])
        self.assertIn('app.py', complete.call_args.args[3])
        with self.assertRaisesRegex(ValueError, 'Inspect'):
            bot.explain_code_inspection('local', {}, '')
        with self.assertRaisesRegex(ValueError, 'too large'):
            bot.explain_code_inspection('local', {'path': 'app.py', 'content': 'x' * 25000}, '')

    def test_listing_context_and_syntax_checks(self):
        (self.root / 'app').mkdir()
        (self.root / 'app' / 'main.py').write_text('print("ok")\n')
        (self.root / '.env').write_text('secret')
        (self.root / 'linked').symlink_to(self.root / 'app' / 'main.py')
        (self.root / 'node_modules').mkdir()
        (self.root / 'node_modules' / 'ignored.js').write_text('x')
        result = self.space.list_files()
        self.assertEqual(result['files'], ['app/main.py'])
        self.assertFalse(result['limited'])
        drafts = self.space.propose_batch('a', [
            ('app/main.py', 'print("ok")\n', 'def broken(:\n'),
            ('app/config.json', None, '{"valid": true}'),
        ])
        self.assertEqual(len(drafts), 2)
        self.assertIn('Syntax issue', drafts[0]['check'])
        self.assertIn('syntax OK', drafts[1]['check'])
        self.assertEqual((self.root / 'app' / 'main.py').read_text(), 'print("ok")\n')
        self.assertFalse((self.root / 'app' / 'config.json').exists())
        self.space.apply('a', drafts[1]['proposal'])
        self.assertEqual((self.root / 'app' / 'config.json').read_text(), '{"valid": true}')
        self.space.discard('a', drafts[0]['proposal'])

    def test_batch_model_output_and_read_only_references(self):
        bot = Assistant({'models': {'local': 'ollama:coder'}, 'profiles': {}}, self.root / 'db')
        targets = {'a.py': None, 'b.py': 'old'}
        references = {'readme.txt': 'existing project context'}
        result = {'files': [{'path': 'a.py', 'content': 'print(1)'}, {'path': 'b.py', 'content': 'print(2)'}]}
        with patch('ollama88.complete', return_value=json.dumps(result)) as complete:
            self.assertEqual(bot.propose_code_batch('local', 'make app', targets, references), {'a.py':'print(1)', 'b.py':'print(2)'})
        self.assertIn('existing project context', complete.call_args.args[1])
        for bad in ('not json', json.dumps({'files': [{'path':'../../outside', 'content':'bad'}, {'path':'b.py', 'content':'x'}]}), json.dumps({'files': [{'path':'a.py', 'content':'x'}, {'path':'a.py', 'content':'x'}]})):
            with patch('ollama88.complete', return_value=bad), self.assertRaisesRegex(ValueError, 'valid JSON'):
                bot.propose_code_batch('local', 'make app', targets, references)

    def test_codegen_uses_selected_model_and_does_not_run_code(self):
        bot = Assistant({'models': {'local': 'ollama:coder'}, 'profiles': {}}, self.root / 'db')
        with patch('ollama88.complete', return_value='```python\nprint("hello")\n```') as complete:
            text = bot.propose_code('local', 'app.py', 'build a greeting', 'old text')
        self.assertEqual(text, 'print("hello")\n')
        self.assertIn('old text', complete.call_args.args[1])
        self.assertFalse((self.root / 'app.py').exists())
        with self.assertRaisesRegex(ValueError, 'coding-capable'):
            bot.propose_code('Local tools', 'a', 'build it', None)


class CodingRunnerTest(unittest.TestCase):
    def test_container_constraints_and_harness(self):
        command = code_runner.command('trusted-python:local', '/tmp/snapshot', 'test-name')
        for flag in ('--pull=never', '--network=none', '--read-only', f'--user={os.getuid() or 65534}:{os.getgid() or 65534}', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--pids-limit=64', '--memory=256m'):
            self.assertIn(flag, command)
        self.assertIn('type=bind,src=/tmp/snapshot,dst=/project,readonly', command)
        self.assertNotIn('sh', command)
        with TemporaryDirectory() as folder:
            run = lambda: subprocess.run([sys.executable, '-I', '-B', '-c', code_runner.HARNESS], cwd=folder, text=True, capture_output=True, timeout=10)
            result = run()
            self.assertEqual(result.returncode, 2)
            self.assertIn('No Python unittest tests', result.stdout)
            (Path(folder) / 'test_sample.py').write_text('import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertEqual(1,1)\n')
            self.assertEqual(run().returncode, 0)

    def test_snapshot_and_safe_mocked_execution(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'work'
            root.mkdir()
            (root / 'test_app.py').write_text('not executed by this test')
            (root / '.env').write_text('secret')
            space = CodeWorkspace(str(root))
            self.addCleanup(space.close)
            actual = subprocess.Popen
            def fake_popen(args, **kwargs):
                mount = args[args.index('--mount') + 1]
                snapshot = Path(mount.split('src=')[1].split(',dst=')[0])
                self.assertEqual((snapshot / 'test_app.py').read_text(), 'not executed by this test')
                self.assertFalse((snapshot / '.env').exists())
                return actual([sys.executable, '-c', 'print("mock run")'], **kwargs)
            with patch('code_runner.available', return_value=(True, 'trusted-python:local')), patch('code_runner.subprocess.Popen', side_effect=fake_popen), patch('code_runner.subprocess.run', return_value=SimpleNamespace(returncode=0)):
                result = code_runner.run_tests(space)
            self.assertEqual(result['status'], 0)
            self.assertIn('mock run', result['output'])
            self.assertEqual((root / 'test_app.py').read_text(), 'not executed by this test')

    def test_draft_snapshot_overlays_copies_without_writing_project(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'work'
            root.mkdir()
            (root / 'app.py').write_text('old')
            space = CodeWorkspace(str(root))
            self.addCleanup(space.close)
            p1 = space.propose('a', 'app.py', 'old', 'new')
            p2 = space.propose('a', 'sub/test_app.py', None, 'draft test')
            drafts = space.draft_changes('a', [p1['proposal'], p2['proposal']])
            actual = subprocess.Popen
            def fake_popen(args, **kwargs):
                mount = args[args.index('--mount') + 1]
                snapshot = Path(mount.split('src=')[1].split(',dst=')[0])
                self.assertEqual((snapshot / 'app.py').read_text(), 'new')
                self.assertEqual((snapshot / 'sub/test_app.py').read_text(), 'draft test')
                self.assertEqual((root / 'app.py').read_text(), 'old')
                self.assertFalse((root / 'sub').exists())
                return actual([sys.executable, '-c', 'print("mock run")'], **kwargs)
            with patch('code_runner.available', return_value=(True, 'trusted:local')), patch('code_runner.subprocess.Popen', side_effect=fake_popen), patch('code_runner.subprocess.run', return_value=SimpleNamespace(returncode=0)):
                result = code_runner.run_tests(space, drafts=drafts)
            self.assertEqual(result['draft_files'], ['app.py', 'sub/test_app.py'])
            self.assertEqual((root / 'app.py').read_text(), 'old')
            self.assertFalse((root / 'sub').exists())
            self.assertIsNotNone(space.get_proposal('a', p1['proposal']))
            (root / 'app.py').write_text('changed')
            with patch('code_runner.available', return_value=(True, 'trusted:local')), patch('code_runner.subprocess.Popen') as start:
                with self.assertRaisesRegex(ValueError, 'changed'):
                    code_runner.run_tests(space, drafts=drafts)
                start.assert_not_called()

    def test_draft_snapshot_rechecks_before_starting_container(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'app.py').write_text('old')
            space = CodeWorkspace(folder)
            self.addCleanup(space.close)
            proposal = space.propose('a', 'app.py', 'old', 'draft')
            drafts = space.draft_changes('a', [proposal['proposal']])
            original_read = space.read
            count = 0
            def racing_read(path):
                nonlocal count
                if path == 'app.py':
                    count += 1
                    if count == 3:
                        (root / 'app.py').write_text('changed externally')
                return original_read(path)
            with patch('code_runner.available', return_value=(True, 'trusted:local')), \
                 patch.object(space, 'read', side_effect=racing_read), \
                 patch('code_runner.subprocess.Popen') as start:
                with self.assertRaisesRegex(ValueError, 'changed while preparing'):
                    code_runner.run_tests(space, drafts=drafts)
                start.assert_not_called()
            self.assertEqual((root / 'app.py').read_text(), 'changed externally')
            self.assertIsNotNone(space.get_proposal('a', proposal['proposal']))

    def test_draft_snapshot_rejects_excluded_and_conflicting_paths(self):
        with TemporaryDirectory() as folder:
            space = CodeWorkspace(folder)
            self.addCleanup(space.close)
            with patch('code_runner.available', return_value=(True, 'trusted:local')), patch('code_runner.subprocess.Popen') as start:
                for drafts in ({'../escape': (None, 'x')}, {'node_modules/a.py': (None, 'x')}, {'app': (None, 'x'), 'app/test.py': (None, 'x')}):
                    with self.subTest(drafts=drafts), self.assertRaises(ValueError):
                        code_runner.run_tests(space, drafts=drafts)
                start.assert_not_called()

    def test_output_limit_requests_container_cleanup(self):
        with TemporaryDirectory() as folder:
            space = CodeWorkspace(folder)
            self.addCleanup(space.close)
            actual = subprocess.Popen
            def fake_popen(args, **kwargs):
                return actual([sys.executable, '-c', 'import sys; sys.stdout.write("x"*200000); sys.stdout.flush()'], **kwargs)
            with patch('code_runner.available', return_value=(True, 'trusted:local')), \
                 patch('code_runner.subprocess.Popen', side_effect=fake_popen), \
                 patch('code_runner.subprocess.run', return_value=SimpleNamespace(returncode=0)) as cleanup:
                result = code_runner.run_tests(space)
            self.assertIn('Output limit', result['message'])
            self.assertLessEqual(len(result['output'].encode()), code_runner.MAX_OUTPUT)
            cleanup.assert_called_once()
            self.assertIn('rm', cleanup.call_args.args[0])

    def test_disabled_without_admin_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            ready, message = code_runner.available()
            self.assertFalse(ready)
            self.assertIn('GROVE_CODE_TEST_IMAGE', message)



class CodingHTTPTest(unittest.TestCase):
    def test_review_flow_and_preview_disabled(self):
        # Desktop dashboard behaviour; the Pi Zero W profile disables chat-model
        # drafting, so pin it off to keep this test about the API.
        profile = patch.dict(os.environ, {'GROVE_PROFILE': 'off'})
        profile.start()
        self.addCleanup(profile.stop)
        with TemporaryDirectory() as folder:
            space = CodeWorkspace(folder)
            self.addCleanup(space.close)
            server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), dashboard.Handler)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(thread.join)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            args = SimpleNamespace(preview=False)
            bot = SimpleNamespace(propose_code=lambda *args: 'console.log("hi");\n', propose_code_batch=lambda model, request, targets, refs: {name:'print(1)\n' for name in targets}, explain_code_inspection=lambda model, report, question: 'A static explanation', draft_writing=lambda model, instruction, notes, excerpt: 'A passage')
            def post(req):
                conn = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                try:
                    conn.request('POST', '/api', json.dumps(req), {'Host': '127.0.0.1:8080', 'X-Pi': '1'})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()
            with patch.object(dashboard, 'args', args, create=True), patch.object(dashboard, 'bot', bot, create=True), patch.object(dashboard, 'code_workspace', space):
                code, passage = post(dict(action='writePassage', session='a', model='mock', instruction='write', notes='', excerpt=''))
                self.assertEqual((code, passage['passage']), (200, 'A passage'))
                code, draft = post(dict(action='codeDraft', session='a', path='demo/app.js', request='make app', model='mock'))
                self.assertEqual(code, 200)
                self.assertFalse((Path(folder) / 'demo').exists())
                code, updated = post(dict(action='codeRevise', session='a', proposal=draft['proposal'], content='manual edit'))
                self.assertEqual(code, 200)
                code, _ = post(dict(action='codeApply', session='a', proposal=draft['proposal']))
                self.assertEqual(code, 400)
                code, _ = post(dict(action='codeImprove', session='a', proposal=updated['proposal'], feedback='', model='mock'))
                self.assertEqual(code, 400)
                with patch.object(bot, 'propose_code', side_effect=ValueError('model offline')):
                    code, _ = post(dict(action='codeImprove', session='a', proposal=updated['proposal'], feedback='try', model='mock'))
                    self.assertEqual(code, 400)
                self.assertIsNotNone(space.get_proposal('a', updated['proposal']))
                code, improved = post(dict(action='codeImprove', session='a', proposal=updated['proposal'], feedback='Use console.log', model='mock'))
                self.assertEqual(code, 200)
                self.assertNotEqual(updated['proposal'], improved['proposal'])
                code, _ = post(dict(action='codeApply', session='a', proposal=updated['proposal']))
                self.assertEqual(code, 400)
                draft = improved
                code, _ = post(dict(action='codeApply', session='b', proposal=draft['proposal']))
                self.assertEqual(code, 400)
                code, _ = post(dict(action='codeApply', session='a', proposal=draft['proposal']))
                self.assertEqual(code, 200)
                self.assertEqual((Path(folder) / 'demo/app.js').read_text(), 'console.log("hi");\n')
                (Path(folder) / 'readme.txt').write_text('Reference text')
                code, inspection = post(dict(action='codeInspect', session='a', path='readme.txt'))
                self.assertEqual(code, 200)
                self.assertEqual(inspection['format'], 'UTF-8 text')
                self.assertNotIn('source_excerpt', inspection)
                code, _ = post(dict(action='codeInspect', session='a', path='readme.txt', source='true'))
                self.assertEqual(code, 400)
                code, inspection_with_source = post(dict(action='codeInspect', session='a', path='readme.txt', source=True))
                self.assertEqual(inspection_with_source['source_excerpt'], 'Reference text')
                code, answer = post(dict(action='codeExplain', session='a', model='mock', report=inspection, question='What is this?'))
                self.assertEqual((code, answer['answer']), (200, 'A static explanation'))
                code, _ = post(dict(action='codeInspect', session='a', path='../outside'))
                self.assertEqual(code, 400)
                code, result = post(dict(action='codeFiles', session='a'))
                self.assertEqual(code, 200)
                self.assertIn('readme.txt', result['files'])
                code, result = post(dict(action='codeDraftBatch', session='a', paths=['a.py', 'b.py'], references=['readme.txt'], request='make', model='mock'))
                self.assertEqual(code, 200)
                self.assertEqual(len(result['proposals']), 2)
                self.assertFalse((Path(folder) / 'a.py').exists())
                draft_ids = [p['proposal'] for p in result['proposals']]
                code, recovered = post(dict(action='codeRecover', session='a', proposals=draft_ids))
                self.assertEqual(code, 200)
                self.assertEqual([p['path'] for p in recovered['proposals']], ['a.py', 'b.py'])
                code, recovered = post(dict(action='codeRecover', session='b', proposals=draft_ids))
                self.assertEqual((code, recovered['unavailable'], recovered['proposals']), (200, 2, []))
                with patch('code_runner.run_tests', return_value={'status': 0, 'output': 'mock', 'message': 'done', 'draft_files': ['a.py', 'b.py']}) as run_draft:
                    code, _ = post(dict(action='codeRunDraft', session='b', proposals=draft_ids))
                    self.assertEqual(code, 400)
                    run_draft.assert_not_called()
                    code, preview = post(dict(action='codeRunDraft', session='a', proposals=draft_ids))
                    self.assertEqual(code, 200)
                    self.assertEqual(preview['draft_files'], ['a.py', 'b.py'])
                    run_draft.assert_called_once_with(space, drafts={'a.py': (None, 'print(1)\n'), 'b.py': (None, 'print(1)\n')})
                    self.assertFalse((Path(folder) / 'a.py').exists())
                code, _ = post(dict(action='codeApply', session='a', proposal=result['proposals'][0]['proposal']))
                self.assertEqual(code, 200)
                self.assertTrue((Path(folder) / 'a.py').exists())
                self.assertFalse((Path(folder) / 'b.py').exists())
                code, _ = post(dict(action='codeDraftBatch', session='a', paths=['../bad'], references=[], request='make', model='mock'))
                self.assertEqual(code, 400)
                with patch('code_runner.run_tests', return_value={'status': 0, 'output': 'mock', 'message': 'done'}) as runner:
                    code, output = post(dict(action='codeRun', session='a'))
                    self.assertEqual((code, output['output']), (200, 'mock'))
                    runner.assert_called_once_with(space)
                args.preview = True
                with patch.object(dashboard, 'preview_token', 'secret', create=True):
                    # Call the dispatcher directly: authentication is tested elsewhere.
                    handler = object.__new__(dashboard.Handler)
                    with self.assertRaisesRegex(ValueError, 'disabled'):
                        handler.dispatch(dict(action='codeInfo', session='a'))
                    with self.assertRaisesRegex(ValueError, 'disabled'):
                        handler.dispatch(dict(action='writePassage', session='a'))
                    with self.assertRaisesRegex(ValueError, 'disabled'):
                        handler.dispatch(dict(action='codeInspect', session='a', path='demo/app.js'))
                    with self.assertRaisesRegex(ValueError, 'disabled'):
                        handler.dispatch(dict(action='codeRecover', session='a', proposals=draft_ids))


if __name__ == '__main__':
    unittest.main()
