"""Conservative CPU defaults for the dashboard and its background workers."""
import os

import pi_zero


def configure_cpu_threads():
    """Limit small BLAS/OpenMP workloads unless the operator chose otherwise.

    Call before importing NumPy or launching an OpenMP binary. The Pi Zero W
    profile is applied here too, so every entrypoint that already calls this
    (dashboard, voice service, job workers) gets its limits without new code.
    """
    pi_zero.configure()
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
    os.environ.setdefault('OMP_NUM_THREADS', '1')
    os.environ.setdefault('MKL_NUM_THREADS', '1')
    os.environ.setdefault('NUMEXPR_NUM_THREADS', '1')


def lower_background_priority():
    """Yield CPU to interactive requests without changing numerical work."""
    try:
        adjustment = int(os.environ.get('GROVE_BACKGROUND_NICE', '10'))
    except ValueError:
        adjustment = 10
    if not 0 <= adjustment <= 19:
        adjustment = 10
    try:
        if adjustment:
            os.nice(adjustment)
    except (OSError, AttributeError):
        # A restricted host must not break a job.
        pass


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
    default = min(2, max(1, available-1))
    try:
        requested = int(os.environ.get('GROVE_INFERENCE_THREADS', str(default)))
        if not 1 <= requested <= 64:
            return default
        return min(requested, available)
    except ValueError:
        return default
