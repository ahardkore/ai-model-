"""Detached watchdog for a durable dashboard job; the inherited lock marks it live."""
import ctypes
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from index_publication import recover_index


def worker_parent_death(parent):
    # Linux/Pi: a killed supervisor must not leave an unsupervised worker.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        os._exit(127)
    if os.getppid() != parent:
        os._exit(127)


def main():
    job = Path(sys.argv[1])
    lock_fd = int(sys.argv[2])  # retained until the supervisor exits
    timeout = float(sys.argv[3])
    metadata = json.loads((job / 'metadata.json').read_text(encoding='utf8'))
    label = metadata['label']
    proc = None
    try:
        supervisor_pid = os.getpid()
        proc = subprocess.Popen(metadata['command'], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, pass_fds=(lock_fd,),
                                preexec_fn=lambda: worker_parent_death(supervisor_pid))
        deadline = time.monotonic() + timeout
        cancelled = timed_out = False
        while proc.poll() is None:
            cancelled = (job / 'cancel').exists()
            timed_out = time.monotonic() >= deadline
            if cancelled or timed_out:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                break
            time.sleep(0.1)
        worker_result = job / 'worker-result.json'
        if proc.returncode == 0 and worker_result.exists():
            try:
                result = json.loads(worker_result.read_text(encoding='utf8'))
            except (OSError, ValueError):
                result = {'error': f'Invalid {label.lower()} result'}
        elif cancelled:
            result = {'error': ('Import interrupted; check the library in case it completed before cancellation'
                                if label == 'Import' else
                                'Document indexing interrupted; check the index in case publication completed'
                                if label == 'Document indexing' else f'{label} cancelled')}
        elif timed_out:
            result = {'error': f'{label} exceeded its time limit'}
        else:
            result = {'error': f'{label} failed or exceeded resource limits'}
    except Exception:
        result = {'error': f'{label} could not be started'}
    finally:
        (job / 'upload').unlink(missing_ok=True)
    if label == 'Document indexing':
        try:
            recover_index(job)
        except (OSError, ValueError, KeyError):
            result = {'error': 'Document publication pending; check filesystem permissions and retry'}
    tmp = job / 'result.tmp'
    tmp.write_text(json.dumps(result), encoding='utf8')
    tmp.replace(job / 'result.json')
    (job / 'worker-result.json').unlink(missing_ok=True)
    os.close(lock_fd)


if __name__ == '__main__':
    main()
