"""Conservative CPU defaults for the dashboard and its background workers."""
import os


def configure_cpu_threads():
    """Limit small BLAS/OpenMP workloads unless the operator chose otherwise.

    Call before importing NumPy or launching an OpenMP binary.
    """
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
