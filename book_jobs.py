"""Persistent, bounded dashboard subprocess jobs."""
from contextlib import contextmanager
import file_locks as fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from index_publication import recover_index


HERE = Path(__file__).resolve().parent
BOOK_WORKER = HERE / 'book_job_worker.py'
EVALUATION_WORKER = HERE / 'evaluation_job_worker.py'
ANALYSIS_WORKER = HERE / 'analysis_job_worker.py'
INDEX_WORKER = HERE / 'index_job_worker.py'
SUPERVISOR = HERE / 'job_supervisor.py'
TOKEN = re.compile(r'^[A-Za-z0-9_-]{32}$')
# Windows has no descriptor inheritance and no setsid; the supervisor takes the
# job lock itself instead of inheriting it from this process.
SELF_LOCKING_SUPERVISOR = os.name == 'nt'
SUPERVISOR_FLAGS = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
                    if SELF_LOCKING_SUPERVISOR else 0)


class BookJobs:
    def __init__(self, timeout=600, capacity=32, root=None):
        self.timeout = timeout
        self.capacity = capacity
        self._temporary = TemporaryDirectory() if root is None else None
        self.root = Path(self._temporary.name if self._temporary else root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)
        with self._guard():
            self._recover_inactive()

    def _recover_inactive(self):
        for job in self.root.iterdir():
            if job.is_dir() and TOKEN.fullmatch(job.name) and not self._running(job):
                if (job / 'staging').exists() or (job / 'publication.json').exists():
                    try:
                        recover_index(job)
                    except (OSError, ValueError, KeyError):
                        # Preserve the journal and staged files for a later retry.
                        pass

    @contextmanager
    def _guard(self):
        with (self.root / '.manager.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _running(self, job):
        try:
            with (job / 'active.lock').open('a') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(lock, fcntl.LOCK_UN)
                return False
        except FileNotFoundError:
            return False

    def busy(self):
        """Read active job locks across sessions without exposing their contents."""
        with self._guard():
            jobs=[path for path in self.root.iterdir() if path.is_dir() and TOKEN.fullmatch(path.name)]
            return any(self._running(job) for job in jobs)

    def start(self, database, session, folder, name, preview, expected_generation=None):
        from session_state import current
        generation = current(database, session) if expected_generation is None else expected_generation
        def command(job):
            return [sys.executable, str(BOOK_WORKER), str(Path(database).resolve()), session,
                    str(job / 'upload'), name, '1' if preview else '0', str(generation), str(job / 'worker-result.json')]
        return self._start(session, folder, command, 'Import', upload=True)

    def start_preparation(self, session, folder, name, options):
        def command(job):
            return [sys.executable, str(HERE / 'training_data_worker.py'),
                    str(job / 'upload'), name, json.dumps(options), str(job / 'worker-result.json')]
        return self._start(session, folder, command, 'Training preparation', upload=True)

    def start_evaluation(self, session, folder, model, suite):
        def command(job):
            return [sys.executable, str(EVALUATION_WORKER), str(Path(model).resolve()),
                    str(Path(suite).resolve()), str(job / 'worker-result.json')]
        return self._start(session, folder, command, 'Evaluation')

    def start_comparison(self, session, folder, models):
        def command(job):
            return [sys.executable, str(ANALYSIS_WORKER), 'compare', str(job / 'worker-result.json'),
                    str(job / 'upload'), *(str(Path(path).resolve()) for path in models)]
        return self._start(session, folder, command, 'Comparison', upload=True)

    def start_embeddings(self, session, folder, database):
        def command(job):
            return [sys.executable, str(ANALYSIS_WORKER), 'embeddings', str(job / 'worker-result.json'),
                    str(Path(database).resolve()), session]
        return self._start(session, folder, command, 'Library training')

    def start_chat_model(self, session, folder, root, model):
        def command(job):
            return [sys.executable, str(HERE / 'chat_model_worker.py'), str(job / 'worker-result.json'),
                    str(Path(root).resolve()), model]
        return self._start(session, folder, command, 'Chat model setup')

    def start_index(self, session, folder, studio_root, database, name, semantic):
        def command(job):
            return [sys.executable, str(INDEX_WORKER), str(job / 'worker-result.json'),
                    str(job / 'upload'), str(Path(studio_root).resolve()),
                    str(Path(database).resolve()), name, '1' if semantic else '0']
        return self._start(session, folder, command, 'Document indexing', upload=True)

    def _start(self, session, folder, command, label, upload=False):
        with self._guard():
            self._recover_inactive()
            existing = sorted((p for p in self.root.iterdir() if p.is_dir() and TOKEN.fullmatch(p.name)),
                              key=lambda p: p.stat().st_mtime)
            if any((job / 'publication.json').exists() for job in existing):
                raise ValueError('Document publication pending; check filesystem permissions')
            if any(self._running(job) for job in existing):
                raise ValueError(f'{label} is already running')
            while len(existing) >= self.capacity:
                shutil.rmtree(existing.pop(0))
            token = secrets.token_urlsafe(24)
            job = self.root / token
            job.mkdir(mode=0o700)
            try:
                if upload:
                    shutil.move(str(Path(folder.name) / 'upload'), str(job / 'upload'))
                # The metadata and any input can contain private user data.
                (job / 'metadata.json').write_text(json.dumps({'session': session, 'label': label,
                                                               'command': command(job)}), encoding='utf8')
                with (job / 'active.lock').open('a') as lock:
                    if not SELF_LOCKING_SUPERVISOR:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    proc = subprocess.Popen(
                        [sys.executable, str(SUPERVISOR), str(job),
                         '-1' if SELF_LOCKING_SUPERVISOR else str(lock.fileno()), str(self.timeout)],
                        pass_fds=() if SELF_LOCKING_SUPERVISOR else (lock.fileno(),),
                        start_new_session=not SELF_LOCKING_SUPERVISOR,
                        creationflags=SUPERVISOR_FLAGS,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if SELF_LOCKING_SUPERVISOR:
                        self._await_supervisor(job, proc)
                # Reap our child while this dashboard is alive; the supervisor
                # owns the watchdog and result even if the dashboard exits.
                threading.Thread(target=proc.wait, daemon=True).start()
            except Exception:
                shutil.rmtree(job, ignore_errors=True)
                raise
            finally:
                folder.cleanup()
            return token

    def _await_supervisor(self, job, proc, seconds=30):
        """Windows: wait until the supervisor holds the lock it took itself.

        Without this the job would look finished for the moment between the
        spawn and the supervisor's own lock, and a poll would report failure.
        """
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if (job / 'started').exists():
                return
            if proc.poll() is not None:
                break
            time.sleep(0.02)
        raise ValueError('The job supervisor could not be started')

    def get(self, token, session, cancel=False):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError('Unknown job')
        with self._guard():
            job = self.root / token
            try:
                metadata = json.loads((job / 'metadata.json').read_text(encoding='utf8'))
            except (OSError, ValueError):
                raise ValueError('Unknown job') from None
            if (not isinstance(metadata, dict) or not isinstance(metadata.get('label'), str)
                    or metadata.get('session') != session):
                raise ValueError('Unknown job')
            if not self._running(job) and ((job / 'staging').exists() or (job / 'publication.json').exists()):
                try:
                    recover_index(job)
                except (OSError, ValueError, KeyError):
                    return dict(state='done', error='Document publication pending; check filesystem permissions')
            result = job / 'result.json'
            if result.exists():
                try:
                    payload = json.loads(result.read_text(encoding='utf8'))
                    if not isinstance(payload, dict):
                        raise ValueError('Invalid job result')
                    return dict(payload, state='done')
                except (OSError, ValueError):
                    return dict(state='done', error='Invalid job result')
            if self._running(job):
                if cancel:
                    (job / 'cancel').touch(mode=0o600)
                response = dict(state='running')
                if metadata['label'] == 'Chat model setup':
                    response['cancelling'] = (job / 'cancel').exists()
                    try:
                        status = job / 'progress.json'
                        if status.stat().st_size <= 1024:
                            progress = json.loads(status.read_text(encoding='utf8'))
                            phases = {'runtime_ready', 'downloading_runtime', 'verifying_runtime',
                                      'extracting_runtime', 'starting_runtime', 'downloading_model', 'registering_model'}
                            if isinstance(progress, dict) and progress.get('phase') in phases:
                                response['progress'] = {'phase': progress['phase']}
                                completed, total = progress.get('completed'), progress.get('total')
                                if (type(completed) is int and type(total) is int and
                                        0 <= completed <= total <= 50 * 1024**3 and total):
                                    response['progress'].update(completed=completed, total=total)
                    except (OSError, ValueError, TypeError):
                        pass
                return response
            # No supervisor owns the lock and no result was committed.
            (job / 'upload').unlink(missing_ok=True)
            return dict(state='done', error=f"{metadata['label']} interrupted; check the library for completed imports")
