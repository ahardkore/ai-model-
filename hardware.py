"""Linux hardware report and conservative starting points, not capacity guarantees."""
import os
from cpu_policy import available_cpus, inference_threads
from memory_policy import effective_memory
import platform
from functools import lru_cache
from pathlib import Path
import pi_zero


def report():
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemTotal', 'MemAvailable'):
                memory[key] = int(value.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    board, architecture, cores = identity()
    host_memory = memory
    memory = effective_memory(host_memory)
    available = memory.get('MemAvailable', 0)
    size = 32 if available < 1024 else 64 if available < 3072 else 128
    profile = pi_zero.profile()
    training = (f'--width {size} --context {size} --heads 2' if profile['training_enabled']
                else 'Training is disabled on the Pi Zero W profile; this board runs inference only.')
    return dict(board=board, architecture=architecture, cores=cores, available_cores=available_cpus(), inference_threads=inference_threads(),
                memory_mib=memory, host_memory_mib=host_memory, suggested_training_flags=training, profile=profile)


@lru_cache(maxsize=1)
def identity():
    try:
        board = Path('/proc/device-tree/model').read_text().strip('\0\n')
    except OSError:
        board = platform.system()
    return board, platform.machine(), os.cpu_count()
