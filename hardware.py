"""Linux hardware report and conservative starting points, not capacity guarantees."""
import os
from cpu_policy import available_cpus, inference_threads
from memory_policy import effective_memory, host_memory
import platform
from functools import lru_cache
from pathlib import Path
import hailo_hat
import low_power
import pi_zero


def report():
    raw = host_memory()  # Linux /proc/meminfo, or the Win32 API on Windows.
    board, architecture, cores = identity()
    memory = effective_memory(raw)
    available = memory.get('MemAvailable', 0)
    size = 32 if available < 1024 else 64 if available < 3072 else 128
    return dict(board=board, architecture=architecture, cores=cores, available_cores=available_cpus(), inference_threads=inference_threads(),
                memory_mib=memory, host_memory_mib=raw, suggested_training_flags=f'--width {size} --context {size} --heads 2',
                profile=pi_zero.profile(), low_power=low_power.profile(),
                hailo_hat=hailo_hat.profile())


@lru_cache(maxsize=1)
def identity():
    try:
        board = Path('/proc/device-tree/model').read_text().strip('\0\n')
    except OSError:
        board = platform.system()
    return board, platform.machine(), os.cpu_count()
