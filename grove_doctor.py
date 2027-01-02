"""Report why Grove feels slow on this computer. Reads and measures only.

    python grove_doctor.py            # human-readable report
    python grove_doctor.py --json     # same data, for a bug report
    python grove_doctor.py --no-probe # skip short sampling/socket probes

Nothing here changes a setting, a model or a file. The report covers the host
(CPU, RAM, load, disk), the Grove defaults actually in effect, the local state
a slow machine usually accumulates (job folders, logs, models) and whether a
background job or a second model runtime is competing for the CPU.

The recommendation lines are the point: every one of them is a setting
the dashboard App settings panel (Conversation settings -> JSON config
files) or a launch-environment variable already reads, so the fix is a
settings change rather than a rebuild. See docs/LOW_POWER.md.
"""
import argparse
import json
import os
import shutil
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIB = 1024 * 1024

# Variables the report explains. GROVE_PROFILE picks a preset; the rest are
# read wherever the relevant work happens (see docs/LOW_POWER.md and
# docs/PI5_AI_HAT.md for the Hailo/Ollama endpoint variables).
ENV_KEYS = ('GROVE_PROFILE', 'GROVE_INFERENCE_THREADS', 'GROVE_HTTP_SLOTS',
            'GROVE_MODEL_IDLE_SECONDS', 'GROVE_SPEECH_CACHE', 'GROVE_IDLE_AUTONOMY',
            'GROVE_BACKGROUND_NICE', 'GROVE_WORKER_TIMEOUT', 'GROVE_ALLOWED_HOSTS',
            'GROVE_BIND_HOST', 'GROVE_ROLLING', 'GROVE_PREVIEW_TOKEN',
            'GROVE_HAILO', 'GROVE_HAILO_LLM', 'GROVE_OLLAMA_HOST', 'GROVE_OLLAMA_PORT')

RECOMMENDATIONS = {
    'database_unsound': 'A Grove database failed its read-only integrity check. Stop the dashboard, copy the data folder aside, and restore from the newest backup that verifies; do not delete the file.',
    'worker_payload': 'The Grove folder is missing files the worker package needs; pull/update the full Grove folder, then restart the dashboard.',
    'low_power': 'Enable the low-power profile (one inference thread, idle model release).',
    'autonomy': 'Stop idle background jobs from competing with chat during the day.',
    'idle_release': 'Release the resident model after it has been idle so RAM and CPU '
                    'are not held by a model nobody is using.',
    'threads': 'Reduce decoding threads so the desktop keeps a core.',
    'big_model': 'Prefer a small .grove model on this machine; a bigger file costs '
                 'proportionally more CPU time per token.',
    'no_decoder': 'The native decoder is missing, so chat falls back to Ollama (or fails). '
                  'Reinstall Grove to restore it.',
    'disk': 'Free disk space: Grove writes job state, logs and checkpoints under grove-data/.',
    'defender': 'If polling and startup are still slow on Windows, excluding the Grove '
                'folder from real-time scanning removes a per-write cost '
                '(Windows Security > Virus & threat protection > Exclusions).',
    'ollama': 'A second Ollama runtime is listening. Close the one you are not using: two '
              'model runtimes fight for the same cores and RAM.',
    'resident': 'Another Grove Python process is running for this folder. Two dashboards '
                'share the port badly; stop the extra one.',
    'hailo_llm': 'A Hailo-10H hat is fitted but Grove still talks to upstream Ollama. '
                 'To run language models on the hat, start hailo-ollama and point '
                 'Grove at it (see docs/PI5_AI_HAT.md).',
    'ollama_exposed': 'Grove is set to reach Ollama on an address other than this machine. '
                      'Ollama has no authentication, and its create and blob routes accept '
                      'uploads, so other hosts can crash or exhaust it. Keep Ollama on '
                      '127.0.0.1, or reach it only over a private network (see '
                      'docs/ARCHITECTURE.md, Ollama endpoint exposure).',
    'ollama_old': 'The Ollama server is older than 0.31.2, the first release with the GGUF '
                  'create hardening (upstream PR 17062). Update Ollama to a current release.',
}


# --------------------------------------------------------------------------
# Measurements
# --------------------------------------------------------------------------

def cpu_ticks():
    """Busy and total jiffies across all CPUs, or None when unsupported.

    /proc/stat's summary row is user, nice, system, idle, iowait, irq,
    softirq, steal, guest, guest_nice. Idle and iowait are not work, so they
    are removed from the busy figure; the total keeps them.
    """
    try:
        fields = Path('/proc/stat').read_text().splitlines()[0].split()
        values = [int(value) for value in fields[1:11]]
    except (OSError, ValueError, IndexError):
        return None
    if len(values) < 5:
        return None
    idle = values[3] + values[4]
    return sum(values) - idle, sum(values)


def cpu_percent(interval=0.4):
    """Busy share of all CPUs over a short sample; None when unsupported.

    Sampling /proc/stat twice is the stdlib option on Linux. Windows has no
    equivalent without psutil, so the report says "unknown" rather than
    inventing a figure.
    """
    first = cpu_ticks()
    if first is None or interval <= 0:
        return None
    time.sleep(interval)
    second = cpu_ticks()
    if second is None:
        return None
    busy = second[0] - first[0]
    total = second[1] - first[1]
    if total <= 0:
        return None
    return round(max(0.0, min(100.0, 100.0 * busy / total)), 1)


def host():
    from cpu_policy import available_cpus, inference_threads
    from memory_policy import host_memory
    memory = host_memory()
    try:
        load = [round(value, 2) for value in os.getloadavg()]
    except (OSError, AttributeError):
        load = None  # Not supplied by Windows.
    try:
        affinity = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        affinity = None
    try:
        disk = shutil.disk_usage(ROOT)
        disk_free = disk.free
        disk_total = disk.total
    except OSError:
        disk_free = disk_total = None
    return dict(
        platform=sys.platform,
        python=sys.version.split()[0],
        executable=sys.executable,
        cpu_count=os.cpu_count(),
        affinity=affinity,
        available_cpus=available_cpus(),
        inference_threads=inference_threads(),
        memory_mib=memory,
        load_average=load,
        disk_free_bytes=disk_free,
        disk_total_bytes=disk_total,
    )


def grove_defaults():
    from hardware import report
    data = report()
    # The dashboard App settings (settings.json "environment") win over
    # the launch environment, exactly as when Grove starts — report the
    # values that will actually be in effect, for the keys this report
    # already explains.
    try:
        saved = json.loads((ROOT / 'settings.json').read_text()).get('environment') or {}
        from user_settings import validate_environment
        saved = validate_environment(saved)
    except Exception:
        saved = {}
    return dict(profile=data.get('profile'), low_power=data.get('low_power'),
                hailo_hat=data.get('hailo_hat'),
                environment={key: saved.get(key, os.environ.get(key)) for key in ENV_KEYS})


def models():
    """Local model files, largest first. Sizes are read, never opened."""
    found = []
    folder = ROOT / 'models'
    try:
        candidates = sorted(folder.glob('*.grove')) + sorted(folder.glob('*.gguf'))
    except OSError:
        candidates = []
    for path in candidates:
        try:
            found.append(dict(name=path.name, bytes=path.stat().st_size))
        except OSError:
            continue
    found.sort(key=lambda row: -row['bytes'])
    decoder = next((name for name in ('grove.exe', 'grove') if (ROOT / name).is_file()), None)
    return dict(count=len(found), largest=found[:5], decoder=decoder)


def local_state(root=None):
    """Sizes and job counts for the folders a slow machine accumulates."""
    base = Path(root or 'grove-data')
    result = dict(path=str(base), exists=base.is_dir(), bytes=0, jobs={}, logs=[])
    if not result['exists']:
        return result
    total = 0
    for path in base.rglob('*'):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            continue
    result['bytes'] = total
    for name in ('book-jobs', 'analysis-jobs', 'evaluation-jobs', 'chat-model-jobs'):
        folder = base / name
        try:
            result['jobs'][name] = sum(1 for _ in folder.iterdir()) if folder.is_dir() else 0
        except OSError:
            result['jobs'][name] = None
    for name in ('training.log', 'improvement/idle-run.log', 'improvement/idle-scheduler.json'):
        path = base / name
        try:
            result['logs'].append(dict(name=name, bytes=path.stat().st_size))
        except OSError:
            continue
    return result


DATABASE_SCAN_LIMIT = 20


def database_health(root=None, limit=DATABASE_SCAN_LIMIT):
    """Read-only quick_check of each SQLite database under the data folder.

    Opens every file read-only, never repairs or rewrites one, and reports
    a problem for any file that is not a readable, sound SQLite database.
    """
    import sqlite3
    base = Path(root or _configured_data_root())
    result = dict(path=str(base), exists=base.is_dir(), checked=0, problems=[], truncated=False)
    if not result['exists']:
        return result
    found = sorted(p for p in base.rglob('*.db') if p.is_file() and not p.is_symlink())
    result['truncated'] = len(found) > limit
    for path in found[:limit]:
        name = path.relative_to(base).as_posix()
        result['checked'] += 1
        try:
            conn = sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True, timeout=5)
            try:
                verdict = [row[0] for row in conn.execute('PRAGMA quick_check')]
            finally:
                conn.close()
            if verdict != ['ok']:
                result['problems'].append(dict(name=name, reason=str(verdict[0] if verdict else 'no result')))
        except sqlite3.Error as error:
            result['problems'].append(dict(name=name, reason=str(error)))
    return result


def autonomy(root=None):
    """Whether idle jobs are allowed and what the scheduler last said."""
    from low_power import autonomy_allowed
    base = Path(root or 'grove-data') / 'improvement'
    state = dict(allowed=autonomy_allowed(), settings=None, scheduler=None)
    try:
        data = json.loads((base / 'autonomy-settings.json').read_text())
        if isinstance(data, dict):
            state['settings'] = {key: data.get(key) for key in ('enabled', 'idle_seconds')}
    except (OSError, ValueError):
        pass
    try:
        data = json.loads((base / 'idle-scheduler.json').read_text())
        if isinstance(data, dict):
            state['scheduler'] = {key: data.get(key) for key in
                                  ('state', 'day', 'runs', 'last_exit_state', 'finished')}
    except (OSError, ValueError):
        pass
    return state


def processes():
    """Best-effort list of running Grove processes, with CPU where readable.

    /proc is used on Linux; Windows has no stdlib process table, so the
    installed shortcut's console window and Task Manager remain the honest
    answer there. Returns [] rather than guessing.
    """
    found = []
    proc = Path('/proc')
    if not proc.is_dir():
        return found
    try:
        entries = list(proc.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
        except OSError:
            continue
        if 'dashboard.py' not in raw and 'daily_improvement' not in raw and 'studio_train' not in raw:
            continue
        row = dict(pid=int(entry.name), command=raw.strip()[:160])
        try:
            status = (entry / 'status').read_text()
            for line in status.splitlines():
                if line.startswith('VmRSS:'):
                    row['rss_mib'] = round(int(line.split()[1]) / 1024, 1)
        except (OSError, ValueError):
            pass
        try:
            fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
            ticks = sum(int(value) for value in fields[11:15])  # utime,stime,cutime,cstime
            row['cpu_seconds'] = round(ticks / 100.0, 1)
        except (OSError, ValueError, IndexError):
            pass
        found.append(row)
    return found


def ollama(port=11434, timeout=0.5):
    """Is something already listening on the local Ollama port?"""
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=timeout):
            return dict(listening=True, port=port)
    except OSError:
        return dict(listening=False, port=port)


def collect(probe=True, root=None):
    report = dict(host=host(), grove=grove_defaults(), models=models(),
                  state=local_state(root), autonomy=autonomy(root))
    try:
        from cluster_setup import payload_status
        report['worker_payload'] = payload_status()
    except Exception:
        report['worker_payload'] = dict(complete=False, missing=[], total=0)
    try:
        import model_benchmark
        report['model_benchmarks'] = model_benchmark.count(root if root is not None else Path(__file__).parent)
    except Exception:
        report['model_benchmarks'] = 0
    try:
        import ollama_exposure
        report['ollama_exposure'] = ollama_exposure.report(probe=probe)
    except Exception:
        report['ollama_exposure'] = dict(problems=[])
    if probe:
        report['databases'] = database_health(root)
        report['host']['cpu_percent'] = cpu_percent()
        report['ollama'] = ollama()
        report['processes'] = processes()
    return report


_doctor_cache = {}


def dashboard_summary():
    """Small cached subset for the dashboard host checklist (no probes).

    Recomputed at most every two minutes: collect() walks the data tree
    and reads host state, which is too much for every status poll.
    """
    import time
    now = time.monotonic()
    cached = _doctor_cache.get('summary')
    if cached is not None and now - _doctor_cache.get('at', 0) < 120:
        return cached
    report = collect(probe=False)
    payload = report.get('worker_payload') or {}
    notes = [dict(key=item['key'], message=item['message'])
             for item in recommend(report)[:6] if isinstance(item, dict) and 'message' in item]
    summary = dict(payload_complete=payload.get('complete') is True,
                   payload_missing=[name for name in payload.get('missing', []) if isinstance(name, str)][:5],
                   recommendations=notes)
    _doctor_cache.update(at=now, summary=summary)
    return summary


# --------------------------------------------------------------------------
# Recommendations
# --------------------------------------------------------------------------

def recommend(report):
    """Turn a report into a list of {key, message, command} entries.

    Pure: it reads the collected mapping only, so it can be tested without
    touching the host.
    """
    host_ = report.get('host') or {}
    grove = report.get('grove') or {}
    models_ = report.get('models') or {}
    state = report.get('state') or {}
    autonomy_ = report.get('autonomy') or {}
    env = (grove.get('environment') or {})
    low = grove.get('low_power') or {}
    items = []

    def add(key, command=None):
        items.append(dict(key=key, message=RECOMMENDATIONS[key], command=command))

    if (report.get('databases') or {}).get('problems'):
        add('database_unsound')

    memory = host_.get('memory_mib') or {}
    available = memory.get('MemAvailable')
    cpus = host_.get('available_cpus') or 0
    # hardware.report() already resolves both of these from the environment,
    # so read the resolved values and fall back to the raw variables.
    idle = low.get('model_idle_seconds') or env.get('GROVE_MODEL_IDLE_SECONDS')
    try:
        idle_seconds = int(idle) if idle not in (None, '') else 0
    except (TypeError, ValueError):
        idle_seconds = 0
    autonomy_off = (low.get('autonomy') is False
                    or not autonomy_.get('allowed')
                    or (autonomy_.get('settings') or {}).get('enabled') is False)

    def variable(name, value):
        return ('set %s=%s' % (name, value) if os.name == 'nt'
                else '%s=%s' % (name, value))

    # One switch covers threads, idle release and autonomy, so it is suggested
    # once instead of repeating its contents as three separate lines.
    suggested_profile = (not low.get('enabled')
                         and (cpus <= 4 or (isinstance(available, int) and available < 3 * 1024)))
    if suggested_profile:
        # A host with at most ~4.5 GiB total (the Pi 5 4 GB case, where
        # only ~2 GiB is usually free) gets the tight tier instead.
        total = memory.get('MemTotal')
        profile_name = 'pi5-4gb' if type(total) is int and total <= 4608 else 'laptop'
        add('low_power', variable('GROVE_PROFILE', profile_name))
    else:
        if not autonomy_off:
            add('autonomy', variable('GROVE_IDLE_AUTONOMY', '0'))
        if idle_seconds <= 0:
            add('idle_release', variable('GROVE_MODEL_IDLE_SECONDS', '300'))
        threads = host_.get('inference_threads') or 1
        if cpus and threads >= max(2, cpus - 1) and cpus <= 4:
            add('threads', variable('GROVE_INFERENCE_THREADS', '1'))

    if (report.get('worker_payload') or {}).get('complete') is False:
        add('worker_payload')

    largest = models_.get('largest') or []
    if largest and isinstance(available, int) and available < 4096:
        if largest[0].get('bytes', 0) > 2 * MIB:
            add('big_model', 'models/Grove-Micro-v0.4.grove')
    if not models_.get('decoder') and sys.platform.startswith('win'):
        add('no_decoder')

    free = host_.get('disk_free_bytes')
    if isinstance(free, int) and free < 2 * 1024 * MIB:
        add('disk')

    if (report.get('ollama') or {}).get('listening') and (report.get('processes') or []):
        add('ollama')
    exposure_problems = (report.get('ollama_exposure') or {}).get('problems') or []
    if 'exposed' in exposure_problems:
        add('ollama_exposed')
    if 'old' in exposure_problems:
        add('ollama_old')
    if len([row for row in (report.get('processes') or [])
            if 'dashboard.py' in (row.get('command') or '')]) > 1:
        add('resident')
    # A 10H hat can hold LLMs on its own 8 GB, but only through hailo-ollama
    # on :8000. If Grove is still aimed at upstream Ollama (:11434), say so
    # once, with the exact switch. Vision-only hats never trigger this, and
    # neither does an operator who explicitly declined the hat LLM
    # (GROVE_HAILO_LLM=0) or autonomous mode, which may already have chosen
    # the hat on its own (llm_decision == 'autonomy' / port already 8000).
    hailo = grove.get('hailo_hat') or {}
    if (hailo.get('llm_capable') and not hailo.get('llm_requested')
            and not hailo.get('llm_declined') and not hailo.get('llm_via_autonomy')
            and hailo.get('llm_decision') != 'autonomy'
            and str(hailo.get('ollama_port') or '') != '8000'):
        port = env.get('GROVE_OLLAMA_PORT')
        if str(port or '').strip() != '8000':
            add('hailo_llm', variable('GROVE_OLLAMA_PORT', '8000'))
    if sys.platform.startswith('win'):
        add('defender')
    if state.get('bytes', 0) > 512 * MIB:
        add('disk')
    return items


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def summary(report):
    """Short human lines; ASCII only so a Windows console can print them."""
    host_ = report.get('host') or {}
    memory = host_.get('memory_mib') or {}
    total = memory.get('MemTotal')
    available = memory.get('MemAvailable')
    low = (report.get('grove') or {}).get('low_power') or {}
    zero = (report.get('grove') or {}).get('profile') or {}
    hailo = (report.get('grove') or {}).get('hailo_hat') or {}
    lines = [
        'Grove doctor - measurements only, nothing is changed.',
        '  platform          %s (Python %s)' % (host_.get('platform'), host_.get('python')),
        '  cpus              %s logical, %s usable, %s decoding thread(s)' % (
            host_.get('cpu_count'), host_.get('available_cpus'), host_.get('inference_threads')),
        '  memory            %s' % ('unknown' if not total else
                                    '%s MiB total, %s MiB available' % (total, available)),
        '  load average      %s' % (host_.get('load_average') or 'not reported'),
        '  cpu busy (sample) %s' % ('%s%%' % host_.get('cpu_percent')
                                   if host_.get('cpu_percent') is not None else 'not sampled'),
        '  profile           %s%s' % (zero.get('name') or 'default',
                                      ' (low-power: %s)' % low.get('name')
                                      if low.get('enabled') else ' (low-power off)'),
        '  idle jobs         %s' % ('allowed' if (report.get('autonomy') or {}).get('allowed')
                                    else 'disabled'),
        '  models            %s local file(s), decoder: %s' % (
            (report.get('models') or {}).get('count'), (report.get('models') or {}).get('decoder') or 'missing'),
        '  grove-data        %s' % ('%s MiB' % round((report.get('state') or {}).get('bytes', 0) / MIB, 1)
                                    if (report.get('state') or {}).get('exists') else 'not created yet'),
    ]
    databases = report.get('databases')
    if databases is not None and databases.get('checked'):
        problems = databases.get('problems') or []
        lines.append('  databases         %d checked, %s%s' % (
            databases['checked'],
            'all sound' if not problems else '%d problem(s): %s' % (
                len(problems), '; '.join('%s (%s)' % (p['name'], p['reason']) for p in problems[:3])),
            ', first %d only' % databases['checked'] if databases.get('truncated') else ''))
    for row in (report.get('processes') or []):
        lines.append('  running           pid %s  %s MiB  %s' % (
            row.get('pid'), row.get('rss_mib', '?'), row.get('command')))
    if (report.get('ollama') or {}).get('listening'):
        lines.append('  ollama            listening on 127.0.0.1:%s' %
                     (report.get('ollama') or {}).get('port'))
    exposure = report.get('ollama_exposure') or {}
    if exposure.get('host'):
        lines.append('  ollama endpoint   %s:%s, %s, %s' % (
            exposure.get('host'), exposure.get('port'),
            'loopback' if exposure.get('loopback') else 'NOT loopback',
            ('version %s' % exposure.get('version')) if exposure.get('version')
            else 'version not reported'))
    if hailo.get('present'):
        lines.append('  ai hat            %s (%s), %s, %s' % (
            hailo.get('name'), hailo.get('arch') or 'chip',
            ('active' if hailo.get('enabled') else 'disabled'),
            ('LLM-capable' if hailo.get('llm_capable') else 'vision only')))
        if hailo.get('package'):
            lines.append('                     apt package: %s' % hailo.get('package'))
        if hailo.get('llm_via_autonomy') or hailo.get('llm_decision') == 'autonomy':
            lines.append('                     llm endpoint: hailo-ollama :%s '
                         '(autonomous decision)' % (hailo.get('ollama_port') or 8000))
    items = recommend(report)
    if items:
        lines.append('')
        lines.append('Suggested next step (apply one line, then restart Grove):')
        for index, item in enumerate(items, 1):
            lines.append('  %s. %s' % (index, item['message']))
            if item['command']:
                lines.append('     %s' % item['command'])
    else:
        lines.append('')
        lines.append('No resource problem was detected from local state.')
    lines.append('')
    lines.append('Notes: percentages and RAM are a snapshot, not a guarantee; '
                 'Grove cannot see other applications competing for the machine.')
    return lines


def _configured_data_root():
    """Data folder from settings.json data_root / GROVE_DATA_ROOT, else grove-data."""
    try:
        from user_settings import data_root_path
        return data_root_path(ROOT)
    except Exception:
        return Path('grove-data')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--json', action='store_true', help='machine-readable output')
    parser.add_argument('--no-probe', action='store_true',
                        help='skip the short CPU sample and local port check')
    parser.add_argument('--data', type=Path, default=None,
                        help='Grove data folder (default: grove-data)')
    args = parser.parse_args(argv)
    try:
        report = collect(probe=not args.no_probe, root=args.data or _configured_data_root())
        report['recommendations'] = recommend(report)
    except Exception as error:  # A diagnostic must never fail with a traceback.
        if args.json:
            print(json.dumps(dict(error='%s: %s' % (type(error).__name__, error)),
                             indent=2, sort_keys=True))
        else:
            print('Grove doctor could not complete: %s: %s' % (type(error).__name__, error))
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    else:
        print('\n'.join(summary(report)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
