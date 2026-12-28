"""Conservative CPU defaults for the dashboard and its background workers."""
import os

import low_power
import pi_zero


def configure_cpu_threads():
    """Limit small BLAS/OpenMP workloads unless the operator chose otherwise.

    Call before importing NumPy or launching an OpenMP binary. The Pi Zero W
    and low-power laptop profiles are applied here too, so every entrypoint
    that already calls this (dashboard, voice service, job workers) gets their
    limits without new code.
    """
    pi_zero.configure()
    low_power.configure()
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
    os.environ.setdefault('OMP_NUM_THREADS', '1')
    os.environ.setdefault('MKL_NUM_THREADS', '1')
    os.environ.setdefault('NUMEXPR_NUM_THREADS', '1')


# Windows priority classes for the same intent as nice +10 / +12.
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
IDLE_PRIORITY_CLASS = 0x00000040


def windows_priority(adjustment):
    """Lower this process's Windows priority class; False where unsupported.

    ``os.nice`` does not exist on Windows, so background training, book,
    analysis and idle-improvement workers used to run at normal priority
    there and compete head-on with chat and the desktop. BELOW_NORMAL is the
    closest Windows equivalent of the POSIX nice increment; it still runs,
    just behind interactive work.
    """
    try:
        import ctypes
        priority = IDLE_PRIORITY_CLASS if adjustment >= 12 else BELOW_NORMAL_PRIORITY_CLASS
        kernel32 = ctypes.windll.kernel32
        return bool(kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), priority))
    except (ImportError, AttributeError, OSError):
        return False  # Not Windows, or a restricted runtime.


def lower_background_priority():
    """Yield CPU to interactive requests without changing numerical work."""
    try:
        adjustment = int(os.environ.get('GROVE_BACKGROUND_NICE', '10'))
    except ValueError:
        adjustment = 10
    if not 0 <= adjustment <= 19:
        adjustment = 10
    if not adjustment:
        return
    try:
        os.nice(adjustment)
        return
    except AttributeError:
        pass  # Windows: map the same intent onto a priority class below.
    except OSError:
        return  # A restricted POSIX host must not break a job; nothing else to try.
    windows_priority(adjustment)


def available_cpus():
    """Respect affinity and common Linux cgroup quotas, not just host CPUs."""
    from pathlib import Path
    count = os.cpu_count() or 1
    try:
        count = min(count, len(os.sched_getaffinity(0)))
    except (OSError, AttributeError):
        pass
    try:
        quota, period = Path('/sys/fs/cgroup/cpu.max').read_text().split()
        if quota != 'max':
            count = min(count, max(1, int(quota)//int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        try:
            quota = int(Path('/sys/fs/cgroup/cpu/cpu.cfs_quota_us').read_text())
            period = int(Path('/sys/fs/cgroup/cpu/cpu.cfs_period_us').read_text())
            if quota > 0:
                count = min(count, max(1, quota//period))
        except (OSError, ValueError, ZeroDivisionError):
            pass
    return max(1, count)


def inference_threads():
    """Leave a CPU for the UI where possible; explicit choices remain bounded."""
    available = available_cpus()
    # The low-power profile decodes on one thread even on a many-core laptop,
    # which is what keeps the desktop responsive there. An explicit
    # GROVE_INFERENCE_THREADS still wins.
    default = 1 if low_power.enabled() else min(2, max(1, available-1))
    try:
        requested = int(os.environ.get('GROVE_INFERENCE_THREADS', str(default)))
        if not 1 <= requested <= 64:
            return default
        return min(requested, available)
    except ValueError:
        return default
