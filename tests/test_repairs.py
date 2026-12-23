"""Failure-injection regressions for lifecycle and persistence boundaries."""
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from studio import Studio
from workspace import FIELDS, project
from memory import history
from books import learn
from session_state import current
import native_export


class Repairs(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def studio(self):
        return Studio(self.root, dict(models={}, profiles={}))

    def request(self):
        return dict(action='train', steps=1, width=8, heads=2, layers=1,
                    context=4, merges=0, content='new corpus')

    def test_failed_training_start_preserves_previous_run(self):
        studio = self.studio()
        paths = (studio.state, studio.corpus, studio.options, studio.validation, studio.log)
        for path in paths:
            path.write_bytes(b'previous ' + path.name.encode())
        before = {p: p.read_bytes() for p in paths}
        for failure in ('launch', 'write'):
            with self.subTest(failure=failure):
                if failure == 'launch':
                    context = patch('studio.subprocess.Popen', side_effect=OSError('launch failed'))
                else:
                    original = Path.write_text
                    def fail(path, *args, **kwargs):
                        if path == studio.options:
                            raise OSError('disk full')
                        return original(path, *args, **kwargs)
                    context = patch.object(Path, 'write_text', fail)
                with context, self.assertRaises(OSError):
                    studio.action(self.request())
                self.assertEqual({p: p.read_bytes() for p in paths}, before)
                self.assertEqual(list(self.root.glob('Run-*.job.json')), [])

    def test_stop_escalates_and_bounds_both_waits(self):
        studio = self.studio()
        job = Mock()
        studio.job = job
        job.wait.side_effect = [subprocess.TimeoutExpired('trainer', 3), 0]
        with patch.object(studio, 'status', return_value={'running': True}):
            studio.action({'action': 'stop'})
        job.terminate.assert_called_once()
        job.kill.assert_called_once()
        self.assertEqual([c.kwargs for c in job.wait.call_args_list], [{'timeout': 3}] * 2)

    def test_profiles_corrupt_startup_and_failed_atomic_save(self):
        profiles = self.root / 'profiles.json'
        profiles.write_text('{')
        with self.assertWarns(UserWarning):
            studio = self.studio()
        self.assertEqual(profiles.read_text(), '{')
        profiles.write_text('{"old": "kept"}')
        with patch('studio.os.replace', side_effect=OSError('disk')), self.assertRaises(OSError):
            studio.action(dict(action='profile', name='new', content='value'))
        self.assertEqual(json.loads(profiles.read_text()), {'old': 'kept'})
        self.assertFalse(list(self.root.glob('.profiles-*')))
        for name, content in (([], ''), ('ok', {}), ('', 'text')):
            with self.assertRaises(ValueError):
                studio.action(dict(action='profile', name=name, content=content))
        studio.action(dict(action='profile', name='new', content='value'))
        self.assertEqual(self.studio().cfg['profiles']['new'], 'value')

    def test_import_accepted_before_clear_cannot_repopulate(self):
        db = self.root / 'session.db'
        source = self.root / 'book.txt'
        source.write_text('The battery lasts five hours.')
        accepted = current(db, 'a')
        history(db, 'a', clear=True)
        with self.assertRaisesRegex(ValueError, 'cleared'):
            learn(db, 'a', source, expected_generation=accepted)
        with sqlite3.connect(db) as connection:
            self.assertFalse(connection.execute("SELECT 1 FROM sqlite_master WHERE name='books'").fetchone())
        learn(db, 'a', source, expected_generation=current(db, 'a'))
        # Other sessions are not invalidated by clearing a.
        learn(db, 'b', source, expected_generation=0)

    def test_restore_validates_every_field_before_writing(self):
        db = self.root / 'restore.db'
        empty = dict(format='grove-session-1', **{table: [] for table in FIELDS})
        bad_records = [('work', [['task', None, True]]),
                       ('work', [['task', 'not-a-date', 0]]),
                       ('notes', [[{}, 'body']]), ('turns', ['ab']),
                       ('facts', {'q': 'a'})]
        for table, rows in bad_records:
            data = dict(empty, turns=[['valid', 'answer']])
            data[table] = rows
            with self.subTest(table=table, rows=rows), self.assertRaises(ValueError):
                project(db, 'a', dict(action='restore', data=data))
            self.assertEqual(history(db, 'a'), [])
        project(db, 'a', dict(action='restore', data=dict(empty, work=[['task', '2027-01-02 10:30', 0]])))
        data = project(db, 'a', {'action': 'backup'})
        self.assertEqual(project(db, 'b', dict(action='restore', data=data))['tasks'][0][1:],
                         ('task', '2027-01-02 10:30', 0))

    def test_native_export_concurrency_failure_and_timeout(self):
        self.assertTrue(native_export._slot.acquire(False))
        try:
            with self.assertRaisesRegex(ValueError, 'already running'):
                native_export.export_limited('model', io.BytesIO())
        finally:
            native_export._slot.release()
        with patch('native_export.subprocess.run', side_effect=subprocess.TimeoutExpired('export', 120)):
            with self.assertRaisesRegex(ValueError, 'time limit'):
                native_export.export_limited('model', io.BytesIO())
        with patch('native_export.subprocess.run', return_value=SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(ValueError, 'resource limits'):
                native_export.export_limited('model', io.BytesIO())
        self.assertTrue(native_export._slot.acquire(False))
        native_export._slot.release()

    def test_real_native_export_worker(self):
        import numpy as np
        from tiny import train, quantize
        archive = self.root / 'small.npz'
        np.savez(archive, **quantize(train('abc abc abc', 1, width=8, heads=2, layers=1, context=4)))
        with tempfile.TemporaryFile() as output:
            native_export.export_limited(archive, output)
            self.assertTrue(output.read(8).startswith(b'GROVE'))

    def test_runner_read_failure_always_cleans_up(self):
        import code_runner
        from code_workspace import CodeWorkspace
        actual = subprocess.Popen
        def launch(args, **kwargs):
            return actual(['true'], **kwargs)
        for result in (SimpleNamespace(returncode=1, stderr=b'daemon failed'),
                       SimpleNamespace(returncode=1, stderr=b'Error: No such container: gone'),
                       SimpleNamespace(returncode=0, stderr=b'')):
            space = CodeWorkspace(str(self.root))
            self.addCleanup(space.close)
            with self.subTest(result=result):
                with patch('code_runner.available', return_value=(True, 'trusted:local')), \
                     patch('code_runner.subprocess.Popen', side_effect=launch), \
                     patch('code_runner.subprocess.run', return_value=result) as cleanup, \
                     patch('code_runner.selectors.DefaultSelector') as selector:
                    selector.return_value.register.side_effect = OSError('read failed')
                    report = code_runner.run_tests(space)
                cleanup.assert_called_once()
                self.assertIn('Runner failed', report['message'])
                self.assertEqual('cleanup could not be confirmed' in report['message'],
                                 result.stderr == b'daemon failed')
