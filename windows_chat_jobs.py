"""Session-scoped Windows model setup, bounded and killed with its owner.

Unlike Linux's durable jobs, these jobs stop if the dashboard exits. The lock
prevents separate Grove processes from installing the same runtime at once.
"""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
from windows_job import WindowsJob

WORKER = Path(__file__).with_name('windows_chat_worker.py')
TOKEN = re.compile(r'^[A-Za-z0-9_-]{32}$')
PHASES = {'runtime_ready', 'downloading_runtime', 'verifying_runtime', 'extracting_runtime',
          'starting_runtime', 'downloading_model', 'registering_model'}


class WindowsChatJobs:
    def __init__(self, root, timeout=3600, capacity=32):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout, self.capacity = timeout, capacity
        self.lock = threading.RLock()
        self.active = {}

    def start_chat_model(self, session, folder, root, model):
        from chat_model_setup import MODELS
        if model not in MODELS or not isinstance(session, str) or len(session) > 128:
            folder.cleanup()
            raise ValueError('Invalid model or workspace.')
        import msvcrt
        with self.lock:
            if self.active:
                folder.cleanup()
                raise ValueError('Chat model setup is already running.')
            lockfile = (self.root / '.setup.lock').open('a+b')
            try:
                lockfile.seek(0)
                if not lockfile.read(1):
                    lockfile.write(b'0')
                    lockfile.flush()
                lockfile.seek(0)
                msvcrt.locking(lockfile.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                lockfile.close()
                folder.cleanup()
                raise ValueError('Chat model setup is already running in another Grove window.') from None
            job = None
            work = None
            try:
                existing = sorted((p for p in self.root.iterdir() if p.is_dir() and not p.is_symlink() and TOKEN.fullmatch(p.name)), key=lambda p: p.stat().st_mtime)
                # Setup records contain no documents or model data. Retain only
                # the newest bounded set, never deleting an active job.
                while len(existing) >= self.capacity:
                    old = existing.pop(0)
                    if old.name in self.active:
                        raise ValueError('Chat model setup is already running.')
                    import shutil
                    shutil.rmtree(old)
                token = secrets.token_urlsafe(24)
                work = self.root / token
                work.mkdir()
                (work / 'metadata.json').write_text(json.dumps({'session': session}), encoding='utf8')
                job = WindowsJob()
                proc = job.start([sys.executable, str(WORKER), str(work / 'worker-result.json'), str(Path(root).resolve()), model],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                entry = {'job': job, 'proc': proc, 'lockfile': lockfile, 'cancelled': False}
                self.active[token] = entry
                threading.Thread(target=self._watch, args=(token, work, entry), daemon=True).start()
                return token
            except BaseException:
                if job:
                    job.close()
                lockfile.close()
                if work:
                    import shutil
                    shutil.rmtree(work, ignore_errors=True)
                raise
            finally:
                folder.cleanup()

    def _watch(self, token, work, entry):
        try:
            try:
                entry['proc'].wait(timeout=self.timeout)
                timed_out = False
            except subprocess.TimeoutExpired:
                timed_out = True
            # Closing also kills any remaining descendants.
            entry['job'].close()
            if timed_out:
                entry['proc'].wait(timeout=10)
            if entry['cancelled']:
                result = {'error': 'Chat model setup cancelled. Partial model data may remain.'}
            elif timed_out:
                result = {'error': 'Chat model setup exceeded its time limit.'}
            elif entry['proc'].returncode == 0:
                try:
                    path = work / 'worker-result.json'
                    if path.stat().st_size > 4096:
                        raise ValueError('result too large')
                    result = json.loads(path.read_text(encoding='utf8'))
                    if not isinstance(result, dict):
                        raise ValueError('invalid result')
                except (OSError, ValueError):
                    result = {'error': 'Invalid chat model setup result.'}
            else:
                result = {'error': 'Chat model setup failed or was interrupted.'}
            temp = work / 'result.tmp'
            temp.write_text(json.dumps(result), encoding='utf8')
            temp.replace(work / 'result.json')
        finally:
            entry['job'].close()
            entry['lockfile'].close()
            with self.lock:
                self.active.pop(token, None)

    def get(self, token, session, cancel=False):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ValueError('Unknown job')
        with self.lock:
            work = self.root / token
            try:
                metadata = json.loads((work / 'metadata.json').read_text(encoding='utf8'))
                if metadata.get('session') != session:
                    raise ValueError('Unknown job')
            except (OSError, ValueError, AttributeError):
                raise ValueError('Unknown job') from None
            entry = self.active.get(token)
            if entry:
                if cancel and not entry['cancelled']:
                    entry['cancelled'] = True
                    entry['job'].close()
                response = {'state': 'running', 'cancelling': entry['cancelled']}
                try:
                    path = work / 'progress.json'
                    if path.stat().st_size <= 1024:
                        progress = json.loads(path.read_text(encoding='utf8'))
                        if isinstance(progress, dict) and progress.get('phase') in PHASES:
                            response['progress'] = {'phase': progress['phase']}
                            done, total = progress.get('completed'), progress.get('total')
                            if type(done) is int and type(total) is int and 0 <= done <= total <= 50 * 1024**3 and total:
                                response['progress'].update(completed=done, total=total)
                except (OSError, ValueError, TypeError):
                    pass
                return response
            try:
                result = json.loads((work / 'result.json').read_text(encoding='utf8'))
                if not isinstance(result, dict):
                    raise ValueError('Invalid result')
                return dict(state='done', **result)
            except (OSError, ValueError):
                return {'state': 'done', 'error': 'Chat model setup was interrupted when Grove closed. Partial downloads may remain.'}
