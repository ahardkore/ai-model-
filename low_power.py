"""Low-power profile for laptops and other modest PCs.

The Raspberry Pi Zero W profile (``pi_zero``) is *restrictive*: it refuses
models and actions that cannot work on a 512 MB single core. A laptop is
different. It can run everything Grove offers, but on two or four cores with
a shared thermal budget the defaults that suit a desktop (all the BLAS
threads, a resident model, retained speech model, background autonomy jobs)
can leave the machine hot and unresponsive while the fan runs.

This module changes only *resource defaults*. It never blocks a feature and
never rewrites a model or a setting, so turning it off restores the previous
behaviour exactly.

- ``enabled``: true when ``GROVE_PROFILE`` is ``laptop`` / ``low-power`` /
  ``eco`` / ``pi5`` (``GROVE_PROFILE=default`` opts out). ``pi5`` is an
  alias for the same defaults: a Pi 5 (4x Cortex-A76, 4 GB) is exactly the
  modest host this profile was written for. See docs/PI5_AI_HAT.md.
- ``configure``: idempotently sets conservative environment defaults.
  Operator values already in the environment always win.
- ``autonomy_allowed``: whether idle background jobs may start. Autonomy
  is **on by default** under every profile (including this one); only an
  explicit ``GROVE_IDLE_AUTONOMY=0`` turns it off. The dashboard adds one
  further guard on top: a Pi Zero W never runs idle jobs.
- ``modest`` / ``suggestion``: best-effort host size check used by the
  dashboard's startup hint and by ``grove_doctor.py``.

Stdlib only, and no import of ``cpu_policy`` (which imports this module).
"""
import os
import sys

PROFILE_ENV = 'GROVE_PROFILE'
AUTONOMY_ENV = 'GROVE_IDLE_AUTONOMY'
ALIASES = ('laptop', 'low-power', 'low_power', 'low', 'eco', 'power-saver', 'pi5')

# Environment defaults applied by configure() only when not already set.
ENV_DEFAULTS = {
    # One decoding thread leaves a core for the HTTP server and the browser.
    'GROVE_INFERENCE_THREADS': '1',
    'OPENBLAS_NUM_THREADS': '1',
    'OMP_NUM_THREADS': '1',
    'MKL_NUM_THREADS': '1',
    'NUMEXPR_NUM_THREADS': '1',
    # Give the memory back after five idle minutes; the next request reloads.
    'GROVE_MODEL_IDLE_SECONDS': '300',
    # Do not keep the Vosk model resident between microphone requests.
    'GROVE_SPEECH_CACHE': '0',
    # NOTE: GROVE_IDLE_AUTONOMY is deliberately absent. Autonomy is on by
    # default even under this profile; the operator opts out explicitly
    # with GROVE_IDLE_AUTONOMY=0 (see autonomy_allowed).
}

# 4 logical CPUs (a 2-core/4-thread laptop), or under 8 GiB, is where the
# profile's defaults tend to make the largest difference.
MODEST_CPUS = 4
MODEST_MEMORY_MIB = 8 * 1024


def _value():
    return os.environ.get(PROFILE_ENV, '').strip().lower()


def enabled():
    """True when the low-power profile is active."""
    return _value() in ALIASES


def configure():
    """Apply conservative env defaults if the profile is active.

    Safe to call repeatedly and before importing a numerical backend. Never
    overrides an operator-provided value. Returns ``profile()``.
    """
    if enabled():
        for key, value in ENV_DEFAULTS.items():
            os.environ.setdefault(key, value)
    return profile()


def autonomy_allowed():
    """False only when idle background jobs are explicitly switched off.

    Autonomy is on by default under every profile, including the
    low-power one: an unset variable allows it, and only an explicit
    ``GROVE_IDLE_AUTONOMY=0`` (or ``off``/``false``/``no``/``disabled``)
    stops it. A reader that never called configure() (a report, a test,
    another process) therefore sees the same policy the dashboard would
    apply. The dashboard still refuses idle jobs on a Pi Zero W, whose
    single core cannot spare one.
    """
    value = os.environ.get(AUTONOMY_ENV)
    if value is None:
        return True
    return value.strip().lower() not in ('0', 'off', 'false', 'no', 'disabled')


def resolved():
    """Effective settings: the operator value, else the profile default.

    Never mutates the environment, so a report can describe what the server
    would do without applying it.
    """
    active = enabled()
    return {key: (os.environ.get(key) or (value if active else None))
            for key, value in ENV_DEFAULTS.items()}


def host_memory_mib():
    """Total and available RAM in MiB, or ``{}`` when it cannot be read."""
    from memory_policy import host_memory
    return host_memory()


def modest(cpus=None, memory_mib=None):
    """True when this host is small enough that the profile usually helps.

    ``cpus`` is the usable CPU count and ``memory_mib`` is the mapping from
    ``host_memory()``. Both may be supplied for testing.
    """
    if cpus is None:
        try:
            from cpu_policy import available_cpus
            cpus = available_cpus()
        except (ImportError, OSError):
            cpus = os.cpu_count() or 1
    if memory_mib is None:
        memory_mib = host_memory_mib()
    if cpus <= MODEST_CPUS:
        return True
    available = memory_mib.get('MemAvailable') if isinstance(memory_mib, dict) else None
    total = memory_mib.get('MemTotal') if isinstance(memory_mib, dict) else None
    if isinstance(available, int) and available < 3 * 1024:
        return True
    return isinstance(total, int) and total < MODEST_MEMORY_MIB


def suggestion():
    """One line to show at startup, or None when nothing needs saying."""
    if enabled() or not modest():
        return None
    command = ('set GROVE_PROFILE=laptop' if os.name == 'nt'
               else 'GROVE_PROFILE=laptop')
    return ('Grove: the low-power profile often feels faster on a computer this '
            'size. Enable it with "' + command + '" (see docs/LOW_POWER.md), or '
            'run "python grove_doctor.py" for a full report.')


def profile():
    """Describe the active profile and its limits (JSON-serialisable)."""
    active = enabled()
    effective = resolved()
    return {
        'name': 'laptop' if active else 'default',
        'enabled': active,
        'autonomy': autonomy_allowed(),
        'inference_threads': effective['GROVE_INFERENCE_THREADS'],
        'model_idle_seconds': effective['GROVE_MODEL_IDLE_SECONDS'],
        'speech_cache': effective['GROVE_SPEECH_CACHE'],
        'modest_host': modest(),
        'note': ('Resource defaults only: no feature or model is refused. '
                 'The Pi Zero W profile (GROVE_PROFILE=zero) is the restrictive one.'),
    }


if __name__ == '__main__':
    # A one-liner so the module can be checked on a machine by hand:
    #   python low_power.py
    import json
    configure()
    print(json.dumps(dict(profile=profile(), host_memory_mib=host_memory_mib(),
                          platform=sys.platform, executable=sys.executable),
                     indent=2, sort_keys=True))
