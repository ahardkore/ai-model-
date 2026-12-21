"""Linux hardware report and conservative starting points, not capacity guarantees."""
import os
import platform
from pathlib import Path


def windows_memory():
    """Return physical memory counters when the Windows API is available."""
    import ctypes
    from ctypes import wintypes
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD),
                    ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    info = MEMORYSTATUSEX()
    info.dwLength = ctypes.sizeof(info)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
        return {}
    return {'MemTotal': info.ullTotalPhys // (1024*1024), 'MemAvailable': info.ullAvailPhys // (1024*1024)}


def report():
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable'):
                memory[key] = int(value.split()[0]) // 1024
    except OSError:
        pass
    if os.name == 'nt':
        try:
            memory = windows_memory()
        except (OSError, AttributeError):
            memory = {}
    try:
        board = Path('/proc/device-tree/model').read_text().strip('\0\n')
    except OSError:
        board = platform.system()
    available = memory.get('MemAvailable', 0)
    size = 32 if available < 1024 else 64 if available < 3072 else 128
    return dict(board=board, architecture=platform.machine(), cores=os.cpu_count(),
                memory_mib=memory, suggested_training_flags=f'--width {size} --context {size} --heads 2')
