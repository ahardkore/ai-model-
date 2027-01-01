"""Sense the host Grove runs on and auto-adjust its own performance parameters.

Autonomous mode should make best use of the machine it is on. This module
audits the host (RAM, cores, disk, Hailo hat, Ollama/models, low-power
profile) and deterministically adjusts *performance* parameters only:

- ``settings.json`` ``ollama_context`` — sized to sensed RAM, and raised for a
  Hailo-10H LLM hat (its memory is separate).
- ``improvement.json`` ``benchmark_repetitions`` — sized to cores/RAM.

Every change is logged with its from/to values and can be reversed from the
settings menu; set ``"autotune": false`` to opt out entirely.

Privacy and permission switches (internet access, autonomy on/off, model
choices, budgets) are never touched. Changes are written through
``user_settings.save_all`` (validated, revision-checked, atomic), applied to
the running dashboard when a live callback is supplied, and logged to
``<data_root>/improvement/system-tuning.json`` (data_root from settings.json or
GROVE_DATA_ROOT). Disable with
``"autotune": false`` in improvement.json. Tuning is best-effort: failures are
reported to the caller, never fatal to startup.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

import low_power

_LOG_NAME = 'system-tuning.json'
_cache = {}


def audit(root='.', data=None):
    """Read-only host sensing built on hardware.report() and grove_doctor.collect()."""
    root = Path(root)
    from grove_doctor import collect, recommend as doctor_recommendations
    from hardware import report as hardware_report
    from user_settings import data_root_path
    sensed = hardware_report()
    doctor = collect(probe=True, root=Path(data) if data is not None else data_root_path(root))
    memory = sensed.get('memory_mib') or {}
    hailo = sensed.get('hailo_hat') or {}
    low = sensed.get('low_power') or {}
    try:
        disk_free = shutil.disk_usage(root).free
    except OSError:
        disk_free = None
    return dict(
        time=datetime.now(timezone.utc).isoformat(),
        board=sensed.get('board'), architecture=sensed.get('architecture'),
        cores=sensed.get('cores'), available_cores=sensed.get('available_cores'),
        memory_mib={'total': memory.get('MemTotal'), 'available': memory.get('MemAvailable')},
        disk_free_bytes=disk_free,
        hailo={'present': hailo.get('present'), 'arch': hailo.get('arch'),
               'llm_capable': hailo.get('llm_capable'), 'ollama_port': hailo.get('ollama_port')},
        low_power={'name': low.get('name'), 'enabled': low.get('enabled'),
                   'modest_host': low.get('modest_host')},
        cpu_percent=(doctor.get('host') or {}).get('cpu_percent'),
        ollama=doctor.get('ollama'),
        models={'count': (doctor.get('models') or {}).get('count')},
        recommendations=doctor_recommendations(doctor),
    )


def recommended_context(total_mib, hailo_llm_capable=False):
    if type(total_mib) is not int or total_mib <= 0:
        return None
    # Chat only sends a handful of recent turns, so a context beyond the
    # adapter's 8192-token default buys no conversation — it only inflates
    # the Ollama server's KV cache (roughly 2 GiB at 32768 tokens for a 7B
    # model), which on a loaded 8-16 GiB machine is the difference between
    # answering and swapping the desktop into a freeze. Cap autotune at
    # 8192; the Hailo hat's memory is separate, so its raise stays.
    if total_mib < 2048:
        value = 2048
    elif total_mib < 4096:
        value = 4096
    else:
        value = 8192
    # The pi5-4gb tight tier: cap at 2048 on a loaded Desktop image
    # (~2 GiB free), but allow 4096 when at least 2.6 GiB is actually
    # free (Pi OS Lite) — the q8_0 KV cache costs a few hundred MiB
    # and the bigger window is worth more than the headroom it eats.
    # The Hailo raise still wins — its KV is not host-resident weights,
    # and the hat path already opted into a bigger context.
    if low_power.tight() and not hailo_llm_capable:
        try:
            available = low_power.host_memory_mib().get('MemAvailable')
        except Exception:
            available = None
        cap = 4096 if type(available) is int and available >= 2600 else 2048
        value = min(value, cap)
    if hailo_llm_capable:
        value = max(value, 16384)
    return value


def recommended_repetitions(cores, total_mib):
    if type(cores) is int and cores >= 8 and type(total_mib) is int and total_mib >= 16384:
        return 5
    if (type(cores) is int and cores <= 2) or (type(total_mib) is int and total_mib < 4096):
        return 2
    return 3


def recommend(audit_data, settings, improvement):
    """Pure: which performance parameters would change on this host, and why."""
    changes = []
    if not isinstance(audit_data, dict):
        return changes
    memory = audit_data.get('memory_mib') or {}
    total = memory.get('total') if isinstance(memory, dict) else None
    hailo_capable = bool((audit_data.get('hailo') or {}).get('llm_capable'))
    target_context = recommended_context(total, hailo_capable)
    if target_context and isinstance(settings, dict):
        current = settings.get('ollama_context')
        effective = current if type(current) is int else 8192
        if effective != target_context:
            changes.append({'file': 'settings', 'key': 'ollama_context',
                            'from': current, 'to': target_context,
                            'reason': 'context sized to host RAM'})
    if isinstance(improvement, dict):
        cores = audit_data.get('available_cores') or audit_data.get('cores')
        target = recommended_repetitions(cores, total)
        current = improvement.get('benchmark_repetitions')
        effective = current if type(current) is int else 3
        if target != effective:
            changes.append({'file': 'improvement', 'key': 'benchmark_repetitions',
                            'from': current, 'to': target,
                            'reason': 'benchmark repetitions sized to host cores/RAM'})
    return changes


def current_parameters(root='.'):
    try:
        import user_settings
        files = user_settings.load_all(Path(root))
    except (OSError, ValueError, TypeError):
        return {}
    settings = files.get('settings', {}).get('data') or {}
    improvement = files.get('improvement', {}).get('data') or {}
    return {'ollama_context': settings.get('ollama_context'),
            'benchmark_repetitions': improvement.get('benchmark_repetitions'),
            'autotune': improvement.get('autotune')}


def _log_path(root, data=None):
    if data is not None:
        return Path(data)/'improvement'/_LOG_NAME
    from user_settings import data_root_path
    return data_root_path(root)/'improvement'/_LOG_NAME


def _write_log(root, result, data=None):
    try:
        from cluster_setup import private_json
        private_json(_log_path(root, data), dict(
            time=(result.get('audit') or {}).get('time'),
            applied=result.get('applied'), disabled=result.get('disabled'),
            changes=result.get('changes') or []))
    except (OSError, ValueError, TypeError):
        pass


def apply(root='.', live=None, data=None):
    """Audit, then adjust performance parameters through the settings path."""
    root = Path(root)
    sensed = audit(root, data=data)
    import user_settings
    files = user_settings.load_all(root)
    settings = files['settings']['data']
    improvement = files['improvement']['data']
    if improvement.get('autotune') is False:
        result = dict(applied=False, disabled=True, changes=[], audit=sensed,
                      recommendations=sensed.get('recommendations'))
        _write_log(root, result, data=data)
        return result
    changes = recommend(sensed, settings, improvement)
    if changes:
        for change in changes:
            files[change['file']]['data'][change['key']] = change['to']
        user_settings.save_all(root, files)
        if live is not None:
            live(changes)
    result = dict(applied=bool(changes), disabled=False, changes=changes, audit=sensed,
                  recommendations=sensed.get('recommendations'))
    _write_log(root, result, data=data)
    return result


def status_summary(root='.', data=None):
    """Last tuning outcome for status responses; cached by log mtime."""
    path = _log_path(root, data)
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return dict(available=False)
    if _cache.get('stamp') != stamp:
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return dict(available=False)
        if not isinstance(data, dict):
            return dict(available=False)
        _cache['stamp'] = stamp
        _cache['data'] = dict(time=data.get('time'), applied=data.get('applied'),
                               disabled=data.get('disabled'),
                               changes=data.get('changes') if isinstance(data.get('changes'), list) else [])
    result = dict(available=True)
    result.update(_cache['data'])
    return result
