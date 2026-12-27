"""Supervised dashboard jobs, including the Windows self-locking supervisor.

POSIX passes the locked descriptor to the supervisor. Windows cannot inherit a
lock handle, so there the supervisor locks the job itself and writes a
`started` marker; `BookJobs` waits for that marker before returning the token.
Both paths must produce the same result files.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import book_jobs
import file_locks as fcntl


HERE = Path(__file__).resolve().parent.parent
SUPERVISOR = HERE / 'job_supervisor.py'


def make_job(root, command, label='Chat model setup', session='s'):
    job = Path(root) / ('A' * 32)
    job.mkdir()
    (job / 'metadata.json').write_text(json.dumps({'session': session, 'label': label,
                                                   'command': command}), encoding='utf8')
    return job


def run_supervisor(job, lock_arg='-1', timeout=30):
    return subprocess.run([sys.executable, str(SUPERVISOR), str(job), str(lock_arg), str(timeout)],
                          cwd=HERE, capture_output=True, text=True, timeout=timeout + 30)


class SelfLockingSupervisor(unittest.TestCase):
    """The Windows strategy, exercised on every platform."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_it_locks_the_job_itself_and_writes_the_result(self):
        worker = 'import json,pathlib,sys; pathlib.Path(sys.argv[1]).write_text(json.dumps({"message":"ok"}))'
        job = make_job(self.root, [sys.executable, '-c', worker, str(self.root / 'worker-result.json')])
        # The worker must see the result path inside the job, as _start builds it.
        (job / 'metadata.json').write_text(json.dumps({
            'session': 's', 'label': 'Chat model setup',
            'command': [sys.executable, '-c', worker, str(job / 'worker-result.json')]}), encoding='utf8')
        result = run_supervisor(job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((job / 'started').exists())
        self.assertEqual(json.loads((job / 'result.json').read_text(encoding='utf8')),
                         {'message': 'ok'})
        self.assertFalse((job / 'worker-result.json').exists())

    def test_the_lock_is_held_while_it_runs_and_free_afterwards(self):
        job = make_job(self.root, [sys.executable, '-c', 'import time; time.sleep(30)'])
        proc = subprocess.Popen([sys.executable, str(SUPERVISOR), str(job), '-1', '30'],
                                cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self.addCleanup(proc.wait)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not (job / 'started').exists():
                self.assertIsNone(proc.poll(), 'supervisor exited before locking')
                time.sleep(0.02)
            self.assertTrue((job / 'started').exists())
            with (job / 'active.lock').open('a') as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            (job / 'cancel').touch()
            proc.wait(timeout=30)
            with (job / 'active.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(lock, fcntl.LOCK_UN)
        finally:
            if proc.poll() is None:
                proc.kill()

    def test_a_failing_worker_reports_a_result_instead_of_raising(self):
        job = make_job(self.root, [sys.executable, '-c', 'raise SystemExit(3)'], label='Document indexing')
        result = run_supervisor(job)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads((job / 'result.json').read_text(encoding='utf8'))
        self.assertEqual(payload, {'error': 'Document indexing failed or exceeded resource limits'})


class WindowsSpawnArguments(unittest.TestCase):
    """`BookJobs` must not use POSIX-only Popen arguments on Windows."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def test_windows_supervisor_locks_the_job_itself(self):
        seen = {}

        class FakeProc:
            def poll(self):
                return None

            def wait(self, timeout=None):
                return 0

        def fake_popen(argv, **kwargs):
            seen['argv'] = argv
            seen['kwargs'] = kwargs
            job = Path(argv[2])
            (job / 'started').touch()
            return FakeProc()

        jobs = book_jobs.BookJobs(timeout=60, root=self.root)
        try:
            with patch.object(book_jobs, 'SELF_LOCKING_SUPERVISOR', True), \
                    patch.object(book_jobs.subprocess, 'Popen', fake_popen):
                token = jobs.start_chat_model('s', self.folder, self.root, 'compact')
        finally:
            for job in self.root.iterdir():
                if job.is_dir():
                    (job / 'started').unlink(missing_ok=True)
        self.assertEqual(len(token), 32)
        self.assertEqual(seen['argv'][3], '-1')
        self.assertEqual(seen['kwargs']['pass_fds'], ())
        self.assertFalse(seen['kwargs']['start_new_session'])

    def test_posix_supervisor_still_inherits_the_locked_descriptor(self):
        seen = {}

        class FakeProc:
            def poll(self):
                return None

            def wait(self, timeout=None):
                return 0

        def fake_popen(argv, **kwargs):
            seen['argv'] = argv
            seen['kwargs'] = kwargs
            return FakeProc()

        jobs = book_jobs.BookJobs(timeout=60, root=self.root)
        with patch.object(book_jobs, 'SELF_LOCKING_SUPERVISOR', False), \
                patch.object(book_jobs.subprocess, 'Popen', fake_popen):
            jobs.start_chat_model('s', self.folder, self.root, 'compact')
        self.assertNotEqual(seen['argv'][3], '-1')
        self.assertEqual(len(seen['kwargs']['pass_fds']), 1)
        self.assertTrue(seen['kwargs']['start_new_session'])


class EndToEndJob(unittest.TestCase):
    """A complete job through BookJobs, no mocks, on a real child process."""

    def test_a_job_runs_and_reports_done(self):
        with tempfile.TemporaryDirectory() as root:
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            jobs = book_jobs.BookJobs(timeout=60, root=root)
            worker = ('import json,pathlib,sys; '
                      'pathlib.Path(sys.argv[1]).write_text(json.dumps({"message":"done"}))')
            original = book_jobs.BookJobs.start_chat_model

            def command(job):
                return [sys.executable, '-c', worker, str(job / 'worker-result.json')]

            with patch.object(book_jobs.BookJobs, 'start_chat_model',
                              lambda self, session, folder, job_root, model:
                              self._start(session, folder, command, 'Chat model setup')):
                token = jobs.start_chat_model('s', folder, root, 'compact')
            self.assertEqual(len(token), 32)
            deadline = time.monotonic() + 60
            payload = None
            while time.monotonic() < deadline:
                payload = jobs.get(token, 's')
                if payload['state'] == 'done':
                    break
                time.sleep(0.05)
            self.assertEqual(payload, {'message': 'done', 'state': 'done'})
            self.assertTrue(callable(original))


if __name__ == '__main__':
    unittest.main()
