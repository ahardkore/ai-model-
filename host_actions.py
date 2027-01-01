"""Owner-run host maintenance for the Grove coordinator machine.

Deliberately narrow: a fixed allowlist of argv commands (no shell, no
free-form input) invoked only from the owner's terminal via
``autonomy_admin.py host status|restart|update``. This module is never
exposed to the chat model, the dashboard, or cluster workers; Grove
cannot grant itself these actions. System-unit restarts are not
elevated with sudo from here — if the OS refuses, the owner is told the
exact command to run.
"""
import shutil
import subprocess
from pathlib import Path

SERVICE_NAME = 'grove.service'
ACTIONS = ('status', 'restart', 'update')
_OUTPUT_CAP = 8000
_TEXT_CAP = 2000


def _default_run(argv, timeout=120, cwd=None):
    """Run one fixed argv list without a shell; return (code, stdout, stderr)."""
    try:
        proc = subprocess.run([str(a) for a in argv], shell=False, cwd=cwd,
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ValueError('Timed out running: ' + ' '.join(str(a) for a in argv))
    except OSError as error:
        raise ValueError('Could not run %s: %s' % (argv[0], error))
    return proc.returncode, (proc.stdout or '')[:_OUTPUT_CAP], (proc.stderr or '')[:_OUTPUT_CAP]


def _trim(text):
    text = (text or '').strip()
    return text[:_TEXT_CAP]


def _service_mode(home=None):
    """'user' when the per-user unit exists, else 'system', else None."""
    home = Path.home() if home is None else Path(home)
    if (home / '.config' / 'systemd' / 'user' / SERVICE_NAME).is_file():
        return 'user'
    if Path('/etc/systemd/system', SERVICE_NAME).is_file():
        return 'system'
    return None


def _systemctl(mode, *args):
    argv = ['systemctl']
    if mode == 'user':
        argv.append('--user')
    return argv + [str(a) for a in args]


def _memory(meminfo_path='/proc/meminfo'):
    """Total/available memory in MiB from /proc/meminfo, or None fields."""
    result = {'total_mib': None, 'available_mib': None}
    try:
        text = Path(meminfo_path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return result
    for line in text.splitlines():
        for key, field in (('MemTotal:', 'total_mib'), ('MemAvailable:', 'available_mib')):
            if line.startswith(key):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        result[field] = int(parts[1]) // 1024
                    except ValueError:
                        pass
    return result


def _disk(root):
    try:
        usage = shutil.disk_usage(str(root))
    except OSError:
        return None
    return {'total_mib': usage.total // (1024 * 1024), 'free_mib': usage.free // (1024 * 1024)}


def _git_head(root, run):
    if not (Path(root) / '.git').exists():
        return None
    try:
        code, out, _err = run(['git', '-C', str(root), 'rev-parse', '--short', 'HEAD'], timeout=15)
    except ValueError:
        return None
    return out.strip()[:40] if code == 0 and out.strip() else None


def status(root, run=_default_run, home=None):
    """Read-only host/service summary; never fails on missing pieces."""
    root = Path(root)
    mode = _service_mode(home)
    info = dict(service_mode=mode, service_state=None, memory=_memory(),
                disk=_disk(root), git_head=_git_head(root, run))
    if mode is not None:
        try:
            _code, out, _err = run(_systemctl(mode, 'is-active', SERVICE_NAME), timeout=15)
            info['service_state'] = _trim(out)[:40] or None
        except ValueError:
            info['service_state'] = None
    return info


def restart(root, run=_default_run, home=None):
    """Restart the Grove service unit. Owner invocation only."""
    mode = _service_mode(home)
    if mode is None:
        raise ValueError('No %s unit found. Install boot autostart with '
                         './install.sh --service (see docs/HOST_ACTIONS.md).' % SERVICE_NAME)
    argv = _systemctl(mode, 'restart', SERVICE_NAME)
    code, out, err = run(argv, timeout=60)
    if code != 0:
        hint = ''
        if mode == 'system':
            hint = ' (a system unit usually needs: sudo systemctl restart %s)' % SERVICE_NAME
        raise ValueError('Service restart failed%s: %s' % (hint, _trim(err or out)))
    return dict(action='restart', mode=mode, ok=True, output=_trim(out + err))


def update(root, run=_default_run, home=None):
    """Fast-forward pull in this checkout, then restart; refuses a dirty tree."""
    root = Path(root)
    code, out, err = run(['git', '-C', str(root), 'status', '--porcelain'], timeout=30)
    if code != 0:
        raise ValueError('git status failed: %s' % _trim(err or out))
    if out.strip():
        raise ValueError('Refusing to update: this checkout has uncommitted '
                         'changes. Commit or stash them first.')
    code, out, err = run(['git', '-C', str(root), 'pull', '--ff-only'], timeout=180)
    if code != 0:
        raise ValueError('git pull --ff-only failed: %s' % _trim(err or out))
    result = dict(action='update', ok=True, pull=_trim(out + err))
    try:
        result['restart'] = restart(root, run=run, home=home)
    except ValueError as error:
        result['restart'] = dict(ok=False, error=str(error))
    return result


def run_host_action(action, root, run=_default_run, home=None):
    """Dispatch one allowlisted owner action; anything else is refused."""
    if action == 'status':
        return status(root, run=run, home=home)
    if action == 'restart':
        return restart(root, run=run, home=home)
    if action == 'update':
        return update(root, run=run, home=home)
    raise ValueError('Choose a host action: status, restart or update.')
