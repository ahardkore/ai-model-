"""Best-effort Linux cgroup RAM budgets; swap is not inference capacity."""
from pathlib import Path, PurePosixPath


def _groups():
    # Common Linux mounts, including nested membership below those mounts.
    # Always inspect the mount root too: a parent can be tighter than a child.
    roots = [(Path('/sys/fs/cgroup'), 'memory.max', 'memory.current'),
             (Path('/sys/fs/cgroup/memory'), 'memory.limit_in_bytes', 'memory.usage_in_bytes')]
    members = {}
    try:
        for line in Path('/proc/self/cgroup').read_text().splitlines():
            _, controllers, name = line.split(':', 2)
            if not controllers or 'memory' in controllers.split(','):
                path = PurePosixPath(name)
                if path.is_absolute() and '..' not in path.parts:
                    members[bool(controllers)] = path.parts[1:]
    except (OSError, ValueError):
        pass
    for index, (root, limit, usage) in enumerate(roots):
        parts = members.get(bool(index), ())
        for depth in range(len(parts), -1, -1):
            yield root.joinpath(*parts[:depth]), limit, usage


def effective_memory(host):
    """Return a copy capped by readable limits/headroom, in whole MiB.

    Unsupported mount layouts fall back to host RAM. Values are estimates that
    race with other processes, not allocations or an OOM prevention guarantee.
    """
    result = dict(host)
    for group, limit_name, usage_name in _groups():
        try:
            limit = int((group / limit_name).read_text().strip())
            if limit <= 0:
                continue
        except (OSError, ValueError):
            continue  # includes v2's literal 'max'
        total = limit // (1024 * 1024)
        available = total
        try:
            usage = int((group / usage_name).read_text().strip())
            if usage >= 0:
                available = max(0, limit - usage) // (1024 * 1024)
        except (OSError, ValueError):
            pass
        result['MemTotal'] = min(result.get('MemTotal', total), total)
        result['MemAvailable'] = min(result.get('MemAvailable', available), available,
                                     result['MemTotal'])
    if 'MemTotal' in result and 'MemAvailable' in result:
        result['MemAvailable'] = max(0, min(result['MemAvailable'], result['MemTotal']))
    return result


def host_memory():
    """Total and available RAM in MiB, or {} when the host cannot report it.

    Linux reads /proc/meminfo, as before. Windows has no /proc, so it asks the
    Win32 API instead of reporting nothing: without this the dashboard's RAM
    meter and the training-size suggestion were empty on Windows. Values are
    a snapshot for display, never a reservation.
    """
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable'):
                memory[key] = int(value.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return memory or windows_memory()


def windows_memory():
    """Windows RAM totals via GlobalMemoryStatusEx; {} on any other host."""
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [('length', ctypes.c_uint32), ('load', ctypes.c_uint32),
                        ('total_phys', ctypes.c_uint64), ('available_phys', ctypes.c_uint64),
                        ('total_page', ctypes.c_uint64), ('available_page', ctypes.c_uint64),
                        ('total_virtual', ctypes.c_uint64), ('available_virtual', ctypes.c_uint64),
                        ('available_extended_virtual', ctypes.c_uint64)]

        status = Status()
        status.length = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return {}
    except (ImportError, AttributeError, OSError):
        return {}  # Not Windows, or a restricted runtime.
    mib = 1024 * 1024
    try:
        return {'MemTotal': int(status.total_phys) // mib,
                'MemAvailable': int(status.available_phys) // mib}
    except (TypeError, ValueError):
        return {}
