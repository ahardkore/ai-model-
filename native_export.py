"""Single-slot, resource-limited native conversion outside the HTTP process."""
from pathlib import Path
import subprocess
import sys
import threading

_slot = threading.BoundedSemaphore(1)


def export_limited(source, stream):
    if not _slot.acquire(blocking=False):
        raise ValueError('A native export is already running; try again shortly')
    try:
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(source)],
                                stdout=stream, stderr=subprocess.PIPE, timeout=120)
        if result.returncode:
            raise ValueError('Native export failed or exceeded its resource limits')
        stream.seek(0)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Native export exceeded its time limit') from error
    finally:
        _slot.release()


def main():
    import resource
    from cpu_policy import configure_cpu_threads, lower_background_priority
    configure_cpu_threads()
    lower_background_priority()
    for kind, limit in ((resource.RLIMIT_AS, 1024**3),
                        (resource.RLIMIT_CPU, 90), (resource.RLIMIT_FSIZE, 512 * 1024**2)):
        resource.setrlimit(kind, (limit, limit))
    from convert import export
    export(Path(sys.argv[1]), sys.stdout.buffer)


if __name__ == '__main__':
    main()
