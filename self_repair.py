"""Self-repair diagnostics: detect state injuries, propose fixes.

The pattern matches the rest of Grove's spine: the system *proposes*,
the owner *applies*. Probes are pure reads over the small state files
Grove keeps about itself (self-state, scheduler state, inbox) plus the
worker-payload completeness check. Fixes are deterministic and
reversible-by-quarantine (injured files are renamed aside, never
deleted): restoring self-state from its .bak, quarantining and
resetting corrupt state, or explaining a fix only the operator can
apply (incomplete Grove folder). Applying a fix records a disposition
and posts to the inbox, so the repair itself becomes part of the
carried history.
"""
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

import self_state

_MAX_FILE = 256 * 1024


def _probe(path, expect_list=False):
    """('missing'|'ok'|'corrupt', data) for a small JSON state file."""
    try:
        if not path.is_file():
            return 'missing', None
        if path.stat().st_size > _MAX_FILE:
            return 'corrupt', None
        data = json.loads(path.read_text(encoding='utf8'))
    except Exception:
        return 'corrupt', None
    if expect_list:
        return ('ok', data) if isinstance(data, list) else ('corrupt', None)
    return ('ok', data) if isinstance(data, dict) else ('corrupt', None)


def _proposal(pid, title, detail, fixable, action):
    return dict(id=pid, title=title, detail=detail, fixable=fixable, action=action)


def diagnose(root):
    """Current repair proposals (fresh reads). Never raises."""
    proposals = []
    base = Path(root) / 'improvement'
    try:
        self_status, _x = _probe(base / 'self.json')
        bak_status, _y = _probe(base / 'self.json.bak')
        if self_status == 'corrupt' and bak_status == 'ok':
            proposals.append(_proposal(
                'self-restore-backup',
                'Self-state file is corrupt; last-good backup available',
                'improvement/self.json cannot be read, but self.json.bak is intact. '
                'Restoring it loses only changes since the last successful save.',
                True, 'restore_self_backup'))
        elif self_status == 'corrupt':
            proposals.append(_proposal(
                'self-reset',
                'Self-state is unrecoverable; start fresh',
                'Both self.json and its backup are unreadable. Quarantine them '
                'and seed a fresh self-state; identity resets to the default.',
                True, 'reset_self_state'))
        sch_status, sch = _probe(base / 'idle-scheduler.json')
        if sch_status == 'corrupt' or (sch_status == 'ok' and isinstance(sch, dict)
                                       and sch.get('budget_invalid') is True):
            proposals.append(_proposal(
                'scheduler-reset',
                'Idle scheduler state is invalid',
                'improvement/idle-scheduler.json is unreadable or marked invalid, '
                'so no idle launches happen today. Quarantining it lets the '
                'scheduler recreate clean state (the daily budget resets).',
                True, 'reset_scheduler_state'))
        inbox_status, _z = _probe(base / 'inbox.json', expect_list=True)
        if inbox_status == 'corrupt':
            proposals.append(_proposal(
                'inbox-reset',
                'Dashboard inbox is unreadable',
                'improvement/inbox.json cannot be parsed, so inbox items are '
                'invisible. Quarantining it starts an empty inbox; the '
                'quarantined file is kept for inspection.',
                True, 'reset_inbox'))
        try:
            from grove_doctor import dashboard_summary
            summary = dashboard_summary()
        except Exception:
            summary = {}
        if summary.get('payload_complete') is False:
            missing = ', '.join(summary.get('payload_missing') or []) or 'some files'
            proposals.append(_proposal(
                'payload-missing',
                'Grove folder is incomplete',
                'Missing: %s. Copy a complete Grove folder over this one '
                '(keeping your data folder), then restart the dashboard.' % missing,
                False, None))
    except Exception:
        pass
    return proposals


def coherence_report(root):
    """Continuity health of the carried self: probes + carried counts.

    'new' before any self-state exists, 'degraded' while a state file
    is unreadable, otherwise 'coherent'. Pure reads; never raises.
    """
    base = Path(root) / 'improvement'
    try:
        self_status, _x = _probe(base / 'self.json')
        bak_status, _y = _probe(base / 'self.json.bak')
        sch_status, _s = _probe(base / 'idle-scheduler.json')
        inbox_status, _i = _probe(base / 'inbox.json', expect_list=True)
    except Exception:
        self_status = bak_status = sch_status = inbox_status = 'corrupt'
    state = self_state.load(root)
    issues = []
    if self_status == 'missing' and bak_status == 'missing':
        status = 'new'
    else:
        if self_status == 'corrupt':
            issues.append('self.json is unreadable' + (
                '; backup intact' if bak_status == 'ok' else '; no intact backup'))
        if sch_status == 'corrupt':
            issues.append('idle-scheduler.json is unreadable')
        if inbox_status == 'corrupt':
            issues.append('inbox.json is unreadable')
        status = 'degraded' if issues else 'coherent'
    commitments = state.get('commitments', [])
    return dict(status=status, issues=issues[:6],
                identity_custom=state.get('identity') != self_state.DEFAULT_IDENTITY,
                commitments_open=sum(1 for c in commitments if c.get('status') == 'open'),
                commitments_closed=sum(1 for c in commitments if c.get('status') != 'open'),
                threads=len(state.get('threads', [])),
                goals_active=sum(1 for g in state.get('goals', [])
                                 if g.get('status') in ('queued', 'deferred')),
                episodes=len(state.get('episodes', [])))


def _quarantine(path, suffix):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = path.with_name(path.name + suffix + stamp)
    path.rename(target)
    return target


def _record(root, proposal):
    try:
        state = self_state.load(root)
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        key = 'repair:' + str(proposal.get('action'))
        text = 'Self-repair applied: %s (%s).' % (proposal.get('title'), now[:10])
        for item in state.get('dispositions', []):
            if item.get('key') == key:
                item.update(text=text, at=now, hits=int(item.get('hits', 1)) + 1)
                break
        else:
            state.setdefault('dispositions', []).insert(
                0, dict(key=key, text=text, at=now, hits=1))
        open_c = sum(1 for c in state.get('commitments', []) if c.get('status') == 'open')
        active_g = sum(1 for g in state.get('goals', [])
                       if g.get('status') in ('queued', 'deferred'))
        ep_key = 'recovery-' + now[:10]
        ep_text = ('Re-cohered after self-repair (%s): %d open commitments, %d threads, '
                   '%d active goals carried forward.' % (
                       proposal.get('action'), open_c,
                       len(state.get('threads', [])), active_g))
        for item in state.get('episodes', []):
            if item.get('key') == ep_key:
                item.update(text=ep_text, at=now)
                break
        else:
            state.setdefault('episodes', []).insert(
                0, dict(key=ep_key, text=ep_text, at=now))
        self_state.save(root, state)
    except Exception:
        pass
    try:
        from inbox import post as inbox_post
        today = datetime.now(timezone.utc).date().isoformat()
        inbox_post(root, 'self_repair', 'Self-repair applied: ' + str(proposal.get('title', '')),
                   str(proposal.get('detail', ''))[:300],
                   key='repair-done-%s-%s' % (proposal.get('action'), today))
    except Exception:
        pass


def apply_fix(root, fix_id):
    """Apply one proposed deterministic fix. Raises ValueError if not applicable."""
    proposals = {p['id']: p for p in diagnose(root)}
    proposal = proposals.get(fix_id)
    if proposal is None:
        raise ValueError('Unknown or stale self-repair proposal: %s' % fix_id)
    if not proposal.get('fixable'):
        raise ValueError('This one cannot be applied automatically: %s' % proposal.get('detail'))
    base = Path(root) / 'improvement'
    action = proposal.get('action')
    detail = ''
    if action == 'restore_self_backup':
        backup = base / 'self.json.bak'
        data = json.loads(backup.read_text(encoding='utf8'))
        if self_state.save(root, data) is None:
            raise ValueError('Could not write the restored self-state.')
        detail = 'Restored self-state from self.json.bak.'
    elif action == 'reset_self_state':
        for name in ('self.json', 'self.json.bak'):
            target = base / name
            if target.is_file():
                _quarantine(target, '.corrupt-')
        if self_state.save(root, {}) is None:
            raise ValueError('Could not seed a fresh self-state.')
        detail = 'Quarantined unreadable self-state files and seeded a fresh state.'
    elif action == 'reset_scheduler_state':
        target = base / 'idle-scheduler.json'
        if target.is_file():
            kept = _quarantine(target, '.invalid-')
            detail = 'Quarantined scheduler state as %s; scheduler recreates it next tick.' % kept.name
        else:
            detail = 'Scheduler state was already absent.'
    elif action == 'reset_inbox':
        target = base / 'inbox.json'
        if target.is_file():
            kept = _quarantine(target, '.corrupt-')
            detail = 'Quarantined inbox as %s; a fresh inbox starts empty.' % kept.name
        else:
            detail = 'Inbox file was already absent.'
    else:
        raise ValueError('Unknown self-repair action: %s' % action)
    _record(root, proposal)
    return dict(applied=True, id=proposal['id'], action=action, detail=detail)
