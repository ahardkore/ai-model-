"""Cross-process advisory file locks; never silently disable exclusion on Windows.

POSIX callers retain flock semantics (including inherited descriptor ownership).
Windows uses a fixed byte-range lock. Descriptor inheritance for supervised jobs
is a separate POSIX-only capability, not supplied by this adapter.
"""
import errno
import os
import time

try:
    from fcntl import flock, LOCK_EX, LOCK_SH, LOCK_NB, LOCK_UN
except ImportError:  # Windows: msvcrt locks are released when the handle closes.
    import msvcrt
    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

    def flock(stream, operation):
        fd=stream if isinstance(stream,int) else stream.fileno()
        if operation not in (LOCK_EX,LOCK_SH,LOCK_EX|LOCK_NB,LOCK_SH|LOCK_NB,LOCK_UN):
            raise ValueError('Unsupported lock operation')
        # Locking one byte beyond EOF is supported by the Windows CRT. All
        # callers use this same offset; the file's contents need not change.
        position=os.lseek(fd,0,os.SEEK_CUR)
        try:
            while True:
                os.lseek(fd,0,os.SEEK_SET)
                try:
                    msvcrt.locking(fd,msvcrt.LK_UNLCK if operation==LOCK_UN else msvcrt.LK_NBLCK,1)
                    return
                except OSError as error:
                    if operation==LOCK_UN or error.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                        raise
                    if operation & LOCK_NB:
                        raise BlockingIOError(errno.EAGAIN,'File lock is held') from None
                    time.sleep(0.05)
        finally:
            os.lseek(fd,position,os.SEEK_SET)
