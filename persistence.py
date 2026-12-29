"""Gated persistence-mechanism artifacts (foundation audit #73, tranche 11).

Owner-directed change: persistence creation is available on hosted
networks under the safety acknowledgment plus installer confirmation.
This module renders standard, inspectable persistence artifacts —
cron.d entries, systemd service+timer pairs, and XDG autostart
desktop entries — each with rollback (removal) instructions in its
header. It never installs anything itself (no crontab writes, no
systemctl calls, no file drops outside the artifact bundle): deployment
is an owner installer action through the existing cluster/installer
paths, so every persistence mechanism Grove can describe is also fully
visible and reversible in the bundle that describes it. Detection of
*unknown* persistence remains the safety-scan/REA side (#73 detection).
"""
import hashlib
import json
import os
from pathlib import Path
import re

KINDS = ('cron', 'systemd', 'autostart')
_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
_USER = re.compile(r'^[a-z_][a-z0-9_-]*$')
_CRON_FIELD = re.compile(r'^(\*|\d+(?:-\d+)?)(?:/\d+)?(?:,(?:\*|\d+(?:-\d+)?)(?:/\d+)?)*$')


def _line(value, label, limit=500):
    if not isinstance(value, str) or not value or len(value) > limit \
            or '\n' in value or '\r' in value:
        raise ValueError('%s must be short single-line text.' % label)
    return value


def _stem(spec):
    name = _line(spec.get('name', ''), 'name', limit=64)
    if not _NAME.fullmatch(name):
        raise ValueError('Persistence name must be a valid file stem.')
    return name


_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _cron_parts_ok(field, low, high):
    for part in field.split(','):
        base, slash, step = part.partition('/')
        if slash and (not step.isdigit() or int(step) < 1):
            return False
        if base == '*':
            continue
        if '-' in base:
            start, _, end = base.partition('-')
            if not (start.isdigit() and end.isdigit()):
                return False
            if not (low <= int(start) <= int(end) <= high):
                return False
        elif not base.isdigit() or not low <= int(base) <= high:
            return False
    return True


def _cron(spec):
    schedule = _line(spec.get('schedule', ''), 'schedule', limit=60)
    fields = schedule.split()
    if len(fields) != 5 or not all(_CRON_FIELD.fullmatch(field) for field in fields):
        raise ValueError('Schedule must be a five-field cron expression (numbers, *, /, -, ,).')
    if not all(_cron_parts_ok(field, low, high)
               for field, (low, high) in zip(fields, _CRON_BOUNDS, strict=False)):
        raise ValueError('Schedule fields are out of range (minute 0-59, hour 0-23, day-of-month 1-31, month 1-12, day-of-week 0-7).')
    user = spec.get('user', 'root')
    if not isinstance(user, str) or not _USER.fullmatch(user):
        raise ValueError('Cron user must be a valid account name.')
    command = _line(spec.get('command', ''), 'command')
    name = _stem(spec)
    content = ('# Grove persistence artifact (#73): cron.d entry "%s".\n'
               '# Rollback: remove this file from /etc/cron.d/ (no restart needed).\n'
               '%s %s %s\n' % (name, schedule, user, command))
    return {'%s.cron' % name: content}


def _systemd(spec):
    name = _stem(spec)
    command = _line(spec.get('command', ''), 'command')
    on_calendar = _line(spec.get('on_calendar', ''), 'on_calendar', limit=100)
    description = _line(spec.get('description', 'Grove persistence service %s' % name),
                        'description', limit=200)
    user = spec.get('user')
    service = ['# Grove persistence artifact (#73): systemd service "%s.service".' % name,
               '# Rollback: systemctl disable --now %s.service %s.timer; remove both files; daemon-reload.' % (name, name),
               '[Unit]',
               'Description=%s' % description,
               'After=network.target',
               '',
               '[Service]',
               'Type=oneshot',
               'ExecStart=%s' % command]
    if user:
        if not isinstance(user, str) or not _USER.fullmatch(user):
            raise ValueError('Service user must be a valid account name.')
        service.append('User=%s' % user)
    service += ['', '[Install]', 'WantedBy=multi-user.target', '']
    timer = ['# Grove persistence artifact (#73): systemd timer "%s.timer".' % name,
             '[Unit]',
             'Description=Timer for %s.service' % name,
             '',
             '[Timer]',
             'OnCalendar=%s' % on_calendar,
             'Persistent=true',
             '',
             '[Install]',
             'WantedBy=timers.target', '']
    return {'%s.service' % name: '\n'.join(service),
            '%s.timer' % name: '\n'.join(timer)}


def _autostart(spec):
    name = _stem(spec)
    exec_line = _line(spec.get('exec', ''), 'exec')
    hidden = 'true' if spec.get('hidden') is True else 'false'
    display_name = _line(spec.get('display_name', name), 'display_name', limit=100)
    content = ('# Grove persistence artifact (#73): XDG autostart entry "%s.desktop".\n'
               '# Rollback: delete this .desktop file from the autostart directory.\n'
               '[Desktop Entry]\nType=Application\nName=%s\nExec=%s\nHidden=%s\nX-GNOME-Autostart-enabled=true\n'
               % (name, display_name, exec_line, hidden))
    return {'%s.desktop' % name: content}


_BUILDERS = {'cron': _cron, 'systemd': _systemd, 'autostart': _autostart}


def generate(kind, spec):
    """Render one persistence bundle kind into {filename: text}."""
    if kind not in _BUILDERS:
        raise ValueError('Persistence kind must be one of: %s.' % ', '.join(KINDS))
    if not isinstance(spec, dict):
        raise ValueError('Persistence spec must be an object.')
    return _BUILDERS[kind](spec)


def _write_private(target, text):
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(text)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def write_persistence(directory, kind, spec, *, acknowledged, installer_confirmed):
    """Write a gated persistence bundle (mode 0600) plus manifest; return its record."""
    if acknowledged is not True:
        raise ValueError('Persistence creation is locked until the owner records the safety '
                         'acknowledgment (same gate as REA gated operations).')
    if installer_confirmed is not True:
        raise ValueError('Persistence creation is an installer-class action and needs '
                         'explicit per-invocation installer confirmation.')
    if kind not in _BUILDERS:
        raise ValueError('Persistence kind must be one of: %s.' % ', '.join(KINDS))
    files = generate(kind, spec)
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for filename in sorted(files):
        target = dest / filename
        _write_private(target, files[filename])
        written.append(dict(name=filename, size=target.stat().st_size,
                            sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
    manifest = dict(kind=kind, installer_class=True, files=written)
    manifest_path = dest / 'grove-persistence.json'
    _write_private(manifest_path, json.dumps(manifest, indent=1, sort_keys=True) + '\n')
    return dict(name=dest.name, kind=kind, files=written,
                manifest=manifest_path.name)
