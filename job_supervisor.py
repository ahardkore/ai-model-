"""Detached watchdog for a durable dashboard job; the job lock marks it live.

POSIX inherits the dashboard's locked descriptor. Windows cannot inherit a lock
handle, so there the supervisor locks the job itself and signals `started` once
it has it. Either way the lock is held for as long as this process lives.
"""
import ctypes
import file_locks as fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from index_publication import recover_index

_JOB_HANDLES = []  # Windows: kill-on-close job objects, one per worker
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def worker_parent_death(parent):
    if os.name == 'nt':
        # No PR_SET_PDEATHSIG on Windows. Supervisor-spawned workers are
        # bound to their supervisor with a kill-on-close job object instead
        # (see worker_job_object); direct launcher children (GGUF worker,
        # Ollama launcher) have no safe equivalent to apply here and simply
        # exit on their own. The prctl path below is Linux/Pi only.
        return
    # Linux/Pi: a killed supervisor must not leave an unsupervised worker.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        os._exit(127)
    if os.getppid() != parent:
        os._exit(127)


def worker_job_object(proc):
    """Windows: the worker dies with this supervisor (there is no PR_SET_PDEATHSIG)."""
    try:
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                                     ctypes.c_void_p, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]

        class BasicLimit(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64),
                        ('PerJobUserTimeLimit', ctypes.c_int64),
                        ('LimitFlags', wintypes.DWORD),
                        ('MinimumWorkingSetSize', ctypes.c_size_t),
                        ('MaximumWorkingSetSize', ctypes.c_size_t),
                        ('ActiveProcessLimit', wintypes.DWORD),
                        ('Affinity', ctypes.c_size_t),
                        ('PriorityClass', wintypes.DWORD),
                        ('SchedulingClass', wintypes.DWORD)]

        class IoCounters(ctypes.Structure):
            _fields_ = [('ReadOperationCount', ctypes.c_uint64),
                        ('WriteOperationCount', ctypes.c_uint64),
                        ('OtherOperationCount', ctypes.c_uint64),
                        ('ReadTransferCount', ctypes.c_uint64),
                        ('WriteTransferCount', ctypes.c_uint64),
                        ('OtherTransferCount', ctypes.c_uint64)]

        class ExtendedLimit(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', BasicLimit),
                        ('IoInfo', IoCounters),
                        ('ProcessMemoryLimit', ctypes.c_size_t),
                        ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t),
                        ('PeakJobMemoryUsed', ctypes.c_size_t)]

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return
        info = ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (not kernel32.SetInformationJobObject(handle, 9, ctypes.byref(info),
                                                 ctypes.sizeof(info))
                or not kernel32.AssignProcessToJobObject(handle, wintypes.HANDLE(int(proc._handle)))):
            kernel32.CloseHandle(handle)
            return
        _JOB_HANDLES.append(handle)
    except (AttributeError, OSError, TypeError, ValueError):
        # The job still runs; only the kill-with-supervisor guarantee is lost.
        pass


def main():
    job = Path(sys.argv[1])
    lock_fd = int(sys.argv[2])  # inherited descriptor, or -1 to lock the job here
    timeout = float(sys.argv[3])
    lock_file = None
    if lock_fd < 0:
        lock_file = (job / 'active.lock').open('a')
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        (job / 'started').touch()
    metadata = json.loads((job / 'metadata.json').read_text(encoding='utf8'))
    label = metadata['label']
    proc = None
    try:
        supervisor_pid = os.getpid()
        if lock_file is None:
            proc = subprocess.Popen(metadata['command'], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, pass_fds=(lock_fd,),
                                    preexec_fn=lambda: worker_parent_death(supervisor_pid))
        else:
            proc = subprocess.Popen(metadata['command'], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=CREATE_NO_WINDOW)
            worker_job_object(proc)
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
    if lock_file is None:
        os.close(lock_fd)
    else:
        lock_file.close()


if __name__ == '__main__':
    main()
