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
- ``tight``: the stricter ``pi5-4gb`` tier for a Pi 5 with 4 GB of RAM,
  where only about 2 GB is typically free once the OS and desktop are
  accounted for. On top of the laptop defaults it caps the GGUF worker's
  address space, disables Playwright/Chromium browser automation
  (``GROVE_DISABLE_BROWSER=1``), lowers per-model RAM admission to tight floors, and releases
  resident models after two idle minutes. Idle autonomy still starts
  under this tier, but only a model whose tight floor fits free RAM is
  admitted; set GROVE_IDLE_AUTONOMY=0 to switch idle jobs off entirely.
  Unlike the laptop tier it does
  refuse two things that cannot fit: browser automation, and a GGUF
  file larger than three quarters of currently free RAM (see
  ``gguf_memory_error``). Every default still yields to an operator-set
  environment value.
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
# The tight tier for a 4 GB Pi 5 with roughly 2 GiB free. ``pi5`` alone is
# the laptop tier above; ``pi5-4gb`` adds the memory survival defaults.
TIGHT_ALIASES = ('pi5-4gb', 'pi5-4g', 'pi5-tight', 'tight')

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
    # NOTE: GROVE_IDLE_AUTONOMY is deliberately absent here and in the
    # tight tier below. Autonomy is on by default under every tier; the
    # operator opts out explicitly with GROVE_IDLE_AUTONOMY=0 (see
    # autonomy_allowed). Under the tight tier, per-model RAM admission
    # (chat_model_setup tight floors) decides what may actually run.
}

# Extra defaults for the tight (pi5-4gb) tier only. configure() applies
# these *before* ENV_DEFAULTS so they win where the two overlap; operator
# values already in the environment win over both.
TIGHT_ENV_DEFAULTS = {
    # A GGUF worker address-space cap that fits a host with ~2 GiB free:
    # the 2048 MiB general default would consume essentially all of it
    # before the dashboard's own memory is counted.
    'GROVE_GGUF_MEMORY_MIB': '1024',
    # Headless Chromium (plus Playwright's driver) needs several hundred
    # MiB before it renders anything; on this tier it is off by default
    # and browser_access.automate() refuses with an explanation. Text
    # fetching still works. Set GROVE_DISABLE_BROWSER=0 to re-enable.
    'GROVE_DISABLE_BROWSER': '1',
    # Give a resident model's memory back after two idle minutes.
    'GROVE_MODEL_IDLE_SECONDS': '120',
    # Fewer concurrent request handlers leave headroom for the one
    # inference thread and the page cache.
    'GROVE_HTTP_SLOTS': '4',
    # Unload the Ollama model after every request instead of letting it
    # squat on ~1 GiB between conversations. The next message pays one
    # reload (seconds for a compact model, from page cache); on this
    # board that trade beats holding the RAM indefinitely.
    'GROVE_OLLAMA_KEEP_ALIVE': '0',
    # Quantized KV cache for GGUF (gguf_worker) — halves KV RAM versus
    # fp16 at the same context. The managed Ollama runtime reads the
    # sibling OLLAMA_KV_CACHE_TYPE name in grove_ollama.ensure().
    'GROVE_GGUF_CACHE_TYPE': 'q8_0',
}

# 4 logical CPUs (a 2-core/4-thread laptop), or under 8 GiB, is where the
# profile's defaults tend to make the largest difference.
MODEST_CPUS = 4
MODEST_MEMORY_MIB = 8 * 1024


def _value():
    return os.environ.get(PROFILE_ENV, '').strip().lower()


def tight():
    """True when the strict pi5-4gb tier is active."""
    return _value() in TIGHT_ALIASES


def enabled():
    """True when either low-power tier is active."""
    return tight() or _value() in ALIASES


def configure():
    """Apply conservative env defaults if the profile is active.

    Safe to call repeatedly and before importing a numerical backend. Never
    overrides an operator-provided value. Returns ``profile()``.
    """
    if tight():
        # Tight defaults first so the overlapping keys (idle seconds)
        # keep the stricter value; setdefault still lets the operator win.
        for key, value in TIGHT_ENV_DEFAULTS.items():
            os.environ.setdefault(key, value)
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
    values = {key: (os.environ.get(key) or (value if active else None))
              for key, value in ENV_DEFAULTS.items()}
    is_tight = tight()
    for key, value in TIGHT_ENV_DEFAULTS.items():
        # Tight-only keys resolve to None while inactive; the one shared
        # key (idle seconds) keeps its laptop-tier value instead.
        values[key] = os.environ.get(key) or (value if is_tight else values.get(key))
    return values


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
    # A host with at most ~4.5 GiB total RAM is the pi5-4gb case: suggest
    # the tight tier, whose defaults are sized for ~2 GiB free.
    total = None
    try:
        total = host_memory_mib().get('MemTotal')
    except Exception:
        total = None
    profile_name = 'pi5-4gb' if type(total) is int and total <= 4608 else 'laptop'
    command = ('set GROVE_PROFILE=' + profile_name if os.name == 'nt'
               else 'GROVE_PROFILE=' + profile_name)
    return ('Grove: the low-power profile often feels faster on a computer this '
            'size. Enable it with "' + command + '" (see docs/LOW_POWER.md), or '
            'run "python grove_doctor.py" for a full report.')


def gguf_memory_error(path):
    """Refuse an oversized GGUF under the tight tier; otherwise None.

    llama.cpp memory-maps the file, but on a host with ~2 GiB free a
    multi-GiB GGUF still pages the whole machine into swap. Under the
    tight tier only, refuse a file larger than three quarters of the
    currently free RAM and name the alternatives. Any failure to measure
    (missing file, unreadable /proc/meminfo) returns None so the normal
    load path reports the real error. The laptop tier never refuses.
    """
    if not tight():
        return None
    try:
        from pathlib import Path
        size = Path(path).stat().st_size
        available_mib = host_memory_mib().get('MemAvailable')
        if type(available_mib) is not int or available_mib <= 0:
            return None
        budget = available_mib * 1024 * 1024 * 3 // 4
        if size <= budget:
            return None
        return ('%s is %d MiB but only %d MiB of RAM is free on this host, and the '
                'pi5-4gb profile caps a single GGUF at three quarters of free RAM. '
                'Choose a smaller GGUF, a built-in native model, or point Grove at a '
                'model on another machine (ollama:/lamq:/cluster:) so the weights '
                'stay off this board.'
                % (Path(path).name, size // (1024 * 1024), available_mib))
    except Exception:
        return None


def profile():
    """Describe the active profile and its limits (JSON-serialisable)."""
    active = enabled()
    effective = resolved()
    return {
        'name': 'pi5-4gb' if tight() else ('laptop' if active else 'default'),
        'enabled': active,
        'tight': tight(),
        'gguf_memory_mib': effective.get('GROVE_GGUF_MEMORY_MIB'),
        'gguf_cache_type': effective.get('GROVE_GGUF_CACHE_TYPE'),
        'ollama_keep_alive': effective.get('GROVE_OLLAMA_KEEP_ALIVE'),
        'browser_disabled': bool(effective.get('GROVE_DISABLE_BROWSER')),
        'autonomy': autonomy_allowed(),
        'inference_threads': effective['GROVE_INFERENCE_THREADS'],
        'model_idle_seconds': effective['GROVE_MODEL_IDLE_SECONDS'],
        'speech_cache': effective['GROVE_SPEECH_CACHE'],
        'modest_host': modest(),
        'note': ('Resource defaults only on the laptop tier: no feature or model is '
                 'refused. The pi5-4gb tight tier additionally disables browser '
                 'automation and refuses oversized GGUF files. The Pi Zero W '
                 'profile (GROVE_PROFILE=zero) is the most restrictive one.'),
    }


if __name__ == '__main__':
    # A one-liner so the module can be checked on a machine by hand:
    #   python low_power.py
    import json
    configure()
    print(json.dumps(dict(profile=profile(), host_memory_mib=host_memory_mib(),
                          platform=sys.platform, executable=sys.executable),
                     indent=2, sort_keys=True))
