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
