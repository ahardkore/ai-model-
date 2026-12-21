"""Windows kill-on-close process containment for trusted Grove setup workers.

This is lifecycle management, not a sandbox. Worker entry points must block
on stdin until the single-byte authorization is received. The parent assigns
that process to the job before sending the byte, so worker-created descendants
also belong to the job. The Windows kernel terminates the job's processes when
the dashboard dies or closes its last job handle.
"""
import os
import subprocess


class WindowsJob:
    def __init__(self, memory_bytes=None, cpu_seconds=None, max_processes=None):
        for value in (memory_bytes, cpu_seconds, max_processes):
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError('Job limits must be positive integers.')
        if os.name != 'nt':
            raise OSError('Windows job objects are only available on Windows')
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in
                        ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                         'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]

        class BASIC_LIMIT(ctypes.Structure):
            _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong),
                        ('PerJobUserTimeLimit', ctypes.c_longlong), ('LimitFlags', wintypes.DWORD),
                        ('MinimumWorkingSetSize', ctypes.c_size_t), ('MaximumWorkingSetSize', ctypes.c_size_t),
                        ('ActiveProcessLimit', wintypes.DWORD), ('Affinity', ctypes.c_size_t),
                        ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

        class EXTENDED_LIMIT(ctypes.Structure):
            _fields_ = [('BasicLimitInformation', BASIC_LIMIT), ('IoInfo', IO_COUNTERS),
                        ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                        ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.CreateJobObjectW(None, None)  # default non-inheritable handle
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = EXTENDED_LIMIT()
        limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
        if memory_bytes is not None:
            limits.BasicLimitInformation.LimitFlags |= 0x00000200  # JOB_MEMORY
            limits.JobMemoryLimit = memory_bytes
        if cpu_seconds is not None:
            limits.BasicLimitInformation.LimitFlags |= 0x00000004  # JOB_TIME
            limits.BasicLimitInformation.PerJobUserTimeLimit = cpu_seconds * 10_000_000
        if max_processes is not None:
            limits.BasicLimitInformation.LimitFlags |= 0x00000008  # ACTIVE_PROCESS
            limits.BasicLimitInformation.ActiveProcessLimit = max_processes
        if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            kernel.CloseHandle(handle)
            raise ctypes.WinError(error)
        self._kernel, self._ctypes, self._handle = kernel, ctypes, handle
        self.process = None

    def start(self, command, **kwargs):
        if self._handle is None or self.process is not None:
            raise RuntimeError('Job is closed or already has a worker')
        # Do not permit overriding the handshake or inheriting arbitrary handles.
        if any(key in kwargs for key in ('stdin', 'close_fds', 'creationflags', 'shell')):
            raise ValueError('Invalid job process options')
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, close_fds=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)
        try:
            if not self._kernel.AssignProcessToJobObject(self._handle, int(proc._handle)):
                raise self._ctypes.WinError(self._ctypes.get_last_error())
            self.process = proc
            proc.stdin.write(b'G')
            proc.stdin.close()
        except BaseException:
            proc.kill()
            proc.wait()
            self.close()
            raise
        return proc

    def close(self):
        if self._handle is not None:
            handle, self._handle = self._handle, None
            self._kernel.CloseHandle(handle)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def wait_for_authorization():
    """Call at worker entry, before downloads or spawning child processes."""
    import sys
    if sys.stdin.buffer.read(1) != b'G':
        raise SystemExit('Worker was not assigned to its Windows job.')
