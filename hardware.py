"""Linux hardware report and conservative starting points, not capacity guarantees."""
import os
from cpu_policy import available_cpus, inference_threads
from memory_policy import effective_memory
import platform
from pathlib import Path


def report():
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable'):
                memory[key] = int(value.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        board = Path('/proc/device-tree/model').read_text().strip('\0\n')
    except OSError:
        board = platform.system()
    host_memory = memory
    memory = effective_memory(host_memory)
    available = memory.get('MemAvailable', 0)
    size = 32 if available < 1024 else 64 if available < 3072 else 128
    return dict(board=board, architecture=platform.machine(), cores=os.cpu_count(), available_cores=available_cpus(), inference_threads=inference_threads(),
                memory_mib=memory, host_memory_mib=host_memory, suggested_training_flags=f'--width {size} --context {size} --heads 2')
