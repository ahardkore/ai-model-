"""Windows import jobs with kernel limits and kill-on-owner-exit.

This contains resource use and process lifetime; it is not an OS sandbox.
Jobs do not survive dashboard exit. SQLite remains responsible for transaction
recovery if an import is interrupted.
"""
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
from windows_job import WindowsJob

TOKEN = re.compile(r'^[A-Za-z0-9_-]{32}$')
WORKER = Path(__file__).with_name('book_job_worker.py')


class WindowsBookJobs:
    def __init__(self, root, timeout=600, capacity=32):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout, self.capacity = timeout, capacity
        self.lock = threading.RLock()
        self.active = {}

    def start(self, database, session, folder, name, preview):
        import msvcrt
        with self.lock:
            if self.active:
                folder.cleanup()
                raise ValueError('An import is already running.')
            lockfile = (self.root / '.manager.lock').open('a+b')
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
                raise ValueError('An import is already running in another Grove window.') from None
            job = work = None
            try:
                existing = sorted((p for p in self.root.iterdir() if p.is_dir() and not p.is_symlink() and TOKEN.fullmatch(p.name)), key=lambda p: p.stat().st_mtime)
                # With the manager lock held no previous import can still own
                # an upload. Clean private leftovers after a killed dashboard.
                for item in existing:
                    (item / 'upload').unlink(missing_ok=True)
                while len(existing) >= self.capacity:
                    shutil.rmtree(existing.pop(0))
                token = secrets.token_urlsafe(24)
                work = self.root / token
                work.mkdir()
                shutil.move(str(Path(folder.name) / 'upload'), str(work / 'upload'))
                (work / 'metadata.json').write_text(json.dumps({'session': session}), encoding='utf8')
                memory = (512 if preview else 768) * 1024 * 1024
                job = WindowsJob(memory_bytes=memory, cpu_seconds=120 if preview else 600, max_processes=1)
                proc = job.start([sys.executable, str(WORKER), str(Path(database).resolve()), session,
                                  str(work / 'upload'), name, '1' if preview else '0', str(work / 'worker-result.json')],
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
            entry['job'].close()
            if timed_out:
                entry['proc'].wait(timeout=10)
            if entry['cancelled']:
                result = {'error': 'Import interrupted; check the library in case it completed before cancellation.'}
            elif timed_out:
                result = {'error': 'Import exceeded its time limit; check the library.'}
            elif entry['proc'].returncode == 0:
                try:
                    path = work / 'worker-result.json'
                    if path.stat().st_size > 4096:
                        raise ValueError('result too large')
                    result = json.loads(path.read_text(encoding='utf8'))
                    if not isinstance(result, dict):
                        raise ValueError('invalid result')
                except (OSError, ValueError):
                    result = {'error': 'Invalid import result; check the library.'}
            else:
                result = {'error': 'Import failed or exceeded resource limits; check the library.'}
            (work / 'result.tmp').write_text(json.dumps(result), encoding='utf8')
            (work / 'result.tmp').replace(work / 'result.json')
        finally:
            entry['job'].close()
            try:
                (work / 'upload').unlink(missing_ok=True)
            finally:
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
                return {'state': 'running'}
            try:
                result = json.loads((work / 'result.json').read_text(encoding='utf8'))
                if not isinstance(result, dict):
                    raise ValueError('invalid result')
                return dict(state='done', **result)
            except (OSError, ValueError):
                return {'state': 'done', 'error': 'Import interrupted when Grove closed; check the library.'}
