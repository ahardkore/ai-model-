"""Linux hardware report and conservative starting points, not capacity guarantees."""
import os
import platform
from pathlib import Path


def load_average():
    """Return the one-minute system load, or None where the OS doesn't expose it."""
    getloadavg = getattr(os, 'getloadavg', None)
    if getloadavg is None:
        return None
    try:
        return round(getloadavg()[0], 2)
    except (OSError, IndexError):
        return None


def report():
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable'):
                memory[key] = int(value.split()[0]) // 1024
    except OSError:
        pass
    try:
        board = Path('/proc/device-tree/model').read_text().strip('\0\n')
    except OSError:
        board = platform.system()
    available = memory.get('MemAvailable', 0)
    size = 32 if available < 1024 else 64 if available < 3072 else 128
    return dict(board=board, architecture=platform.machine(), cores=os.cpu_count(),
                memory_mib=memory, suggested_training_flags=f'--width {size} --context {size} --heads 2')
