"""Backend for the Settings page's web-access section.

Every change runs the same grove_web command the command line uses, so the controls, the blocklists and
the gate apply in exactly one place. The page never edits web.json directly.

The page sends: {"action": "web", "session": ..., "command": NAME, ...}. Commands:
  view (no change), enable, disable, open-on, open-off, stop,
  allow, unallow, approve-domain, revoke-domain, allow-ads, revoke-ads   (field: host)
  schedule (fields: url, hours, subject), unschedule (field: url),
  update-blocklists
"""
import contextlib
import io
import json
import re
from pathlib import Path

import grove_web as gw

HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$')
LOG_LINES = 50


def _run(library, argv):
    """Run one grove_web command and return its output. A refusal becomes a ValueError with the reason."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = gw.main(['--library', str(library), *argv])
    text = out.getvalue().strip()
    if code:
        raise ValueError(text.removeprefix('Refused:').strip() or 'Refused')
    return text


def _host(value):
    host = str(value or '').strip().lower()
    if not HOST.match(host):
        raise ValueError(f'"{value}" is not a domain name such as example.org')
    return host


def view(library):
    """Everything the page shows, read from web.json, the blocklist index and the activity log."""
    state = gw.load_state(library)
    index_path = gw.web_dir(library) / 'blocklists' / 'index.json'
    blocklists = json.loads(index_path.read_text(encoding='utf8')) if index_path.exists() else None
    log_path = gw.web_dir(library) / 'web_log.jsonl'
    log = []
    if log_path.exists():
        for line in log_path.read_text(encoding='utf8').splitlines()[-LOG_LINES:]:
            try:
                log.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return dict(
        enabled=state['enabled'],
        open_browsing=state['open_browsing'],
        allowlist=state['allowlist'],
        approved_domains=state['approved_domains'],
        ad_overrides=state.get('ad_overrides', []),
        schedule=state['schedule'],
        subjects=list(gw.SUBJECTS),
        blocklists=blocklists,
        log=list(reversed(log)),
    )


def handle(library, req):
    command = req.get('command')
    if command == 'view':
        pass
    elif command in ('enable', 'disable', 'open-on', 'open-off'):
        _run(library, [command])
    elif command == 'stop':
        # Stop wins even if one step fails: both switches go off, then the state is shown.
        _run(library, ['disable'])
        _run(library, ['open-off'])
    elif command in ('allow', 'unallow', 'approve-domain', 'revoke-domain', 'allow-ads', 'revoke-ads'):
        _run(library, [command, _host(req.get('host'))])
    elif command == 'schedule':
        url = str(req.get('url', '')).strip()
        try:
            hours = float(req.get('hours', gw.MIN_INTERVAL_HOURS))
        except (TypeError, ValueError):
            raise ValueError('hours must be a number')
        subject = req.get('subject', 'user')
        if subject not in gw.SUBJECTS:
            raise ValueError(f"subject must be one of: {', '.join(gw.SUBJECTS)}")
        _run(library, ['schedule', url, '--hours', str(hours), '--subject', subject])
    elif command == 'unschedule':
        _run(library, ['unschedule', str(req.get('url', '')).strip()])
    elif command == 'update-blocklists':
        _run(library, ['update-blocklists'])
    else:
        raise ValueError(f'unknown web command: {command}')
    return view(library)
