"""Consolidation: distill recent signals into durable self-state.

The deterministic "dreaming" pass. Where the raw logs only accumulate,
this pass reads bounded signals — the latest experiment report, recent
history, scheduler state, inbox pressure — and folds them into
self-state as threads (open loops), dispositions (learned tendencies)
and one-line episodes. Repeated outcome patterns crystallise into
dispositions, a one-line life summary is kept in meta for the frozen
chat context, and drive energies (drives.py) update from the same
signals before the goal refresh. It is idempotent by key: re-running it over the
same signals changes nothing, and its deterministic core runs no model calls (an optional small-model
digest from subconscious.py may follow it), so it is cheap enough for
the idle scheduler to run throttled (every 6 hours,
plus on demand from the dashboard).

``maybe_maintain`` is the scheduler entry point: throttled
consolidation + intrinsic goal refresh + self-repair proposals, with
inbox notifications for genuinely new items only.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import self_state

_AWAITING = ('awaiting_review', 'needs_permission', 'review_changes_requested')
_INTERVAL_SECONDS = 6 * 3600


def _read_json(path, cap=1024 * 1024):
    try:
        if path.stat().st_size > cap:
            return {}
        data = json.loads(path.read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _history(base):
    try:
        from improvement_planner import read_history
        return read_history(base, limit=30)
    except Exception:
        return []


def _upsert(items, key, text, now_iso, hits=None):
    """Insert/update by key; return True when something actually changed."""
    for item in items:
        if item.get('key') == key:
            changed = item.get('text') != text or (hits is not None and item.get('hits') != hits)
            item['text'] = text
            item['at'] = now_iso
            if hits is not None:
                item['hits'] = hits
            return changed
    item = dict(key=key, text=text, at=now_iso)
    if hits is not None:
        item['hits'] = hits
    items.insert(0, item)
    return True


def _experiment_id(latest):
    identifier = latest.get('experiment_id')
    if isinstance(identifier, str) and identifier:
        return identifier
    return Path(str(latest.get('workspace', ''))).parent.name


def _life_summary(state):
    """One-line autobiographical summary for the frozen chat context."""
    outcomes = {}
    for episode in state.get('episodes', []):
        if str(episode.get('key', '')).startswith('digest-'):
            continue
        match = re.match(r'^[^:]+: (\S+) on ', str(episode.get('text', '')))
        if match:
            outcomes[match.group(1)] = outcomes.get(match.group(1), 0) + 1
    parts = []
    total = sum(outcomes.values())
    if total:
        top = sorted(outcomes.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        parts.append('%d episodes on record (%s)' % (
            total, ', '.join('%s x%d' % kv for kv in top)))
    counts = {}
    for item in state.get('commitments', []):
        status = item.get('status', 'open')
        counts[status] = counts.get(status, 0) + 1
    bits = []
    if counts.get('kept'):
        bits.append('%d kept' % counts['kept'])
    if counts.get('broken'):
        bits.append('%d broken' % counts['broken'])
    if counts.get('open'):
        bits.append('%d open' % counts['open'])
    if bits:
        parts.append('commitments: ' + ', '.join(bits))
    if state.get('threads'):
        parts.append('%d open threads' % len(state['threads']))
    active_goals = sum(1 for g in state.get('goals', [])
                       if g.get('status') in ('queued', 'deferred'))
    if active_goals:
        parts.append('%d active goals' % active_goals)
    return '; '.join(parts)[:240]


def consolidate(root, now=None):
    """Fold current signals into self-state. Returns change counts."""
    summary = dict(threads=0, dispositions=0, episodes=0)
    if not self_state.enabled():
        summary['disabled'] = True
        return summary
    now = time.time() if now is None else now
    now_iso = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec='seconds')
    base = Path(root) / 'improvement'
    state = self_state.load(root)
    latest = _read_json(base / 'latest.json')
    expid = _experiment_id(latest)

    if latest.get('state') in _AWAITING and latest.get('changed') and expid:
        goal_text = str(latest.get('goal') or expid)[:110]
        if _upsert(state['threads'], 'exp-' + expid,
                   'Review proposed change from experiment %s: %s' % (expid, goal_text), now_iso):
            summary['threads'] += 1
    elif expid and latest.get('state'):
        text = '%s: %s on %s' % (expid, latest.get('state'), latest.get('day') or 'unknown day')
        if _upsert(state['episodes'], expid, text, now_iso):
            summary['episodes'] += 1

    rows = _history(base)
    failures = {}
    outcomes = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        rid = row.get('experiment_id')
        if rid and row.get('state'):
            text = '%s: %s on %s' % (rid, row.get('state'), row.get('day') or 'unknown day')
            if _upsert(state['episodes'], str(rid), text, now_iso):
                summary['episodes'] += 1
        if row.get('state') == 'failed':
            reason = str(row.get('stop_reason') or 'failed')[:60]
            failures[reason] = failures.get(reason, 0) + 1
        if row.get('state') and row.get('state') != 'failed':
            outcome = str(row['state'])
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
    for reason, count in failures.items():
        if count >= 2:
            text = ('Repeated experiment failures (%s x%d in recent history) '
                    '— diagnose before similar idle work.' % (reason, count))
            if _upsert(state['dispositions'], 'failures:' + reason, text, now_iso, hits=count):
                summary['dispositions'] += 1

    for outcome, count in outcomes.items():
        if count >= 3:
            text = ('Crystallised pattern: experiments often end as "%s" (%d of the '
                    'recent runs) — expect it and check early.' % (outcome[:40], count))
            if _upsert(state['dispositions'], 'pattern:' + outcome[:60], text, now_iso, hits=count):
                summary['dispositions'] += 1

    scheduler = _read_json(base / 'idle-scheduler.json')
    if scheduler.get('state') == 'needs_runner_setup':
        if _upsert(state['threads'], 'runner-setup',
                   'Idle experiments are waiting on a test runner: configure '
                   'GROVE_CODE_TEST_IMAGE locally or enroll a worker for offload.', now_iso):
            summary['threads'] += 1
    if scheduler.get('state') == 'configuration_error':
        if _upsert(state['threads'], 'scheduler-config',
                   'Idle scheduler configuration is invalid; inspect '
                   'improvement/idle-scheduler.json.', now_iso):
            summary['threads'] += 1

    try:
        from inbox import public as inbox_public
        attention = sum(1 for i in inbox_public(Path(root)).get('items', [])
                        if i.get('kind') == 'attention' and not i.get('read'))
    except Exception:
        attention = 0
    if attention >= 3:
        text = ('%d unread attention items are accumulating in the inbox — '
                'review before they bury new signals.' % attention)
        if _upsert(state['dispositions'], 'inbox-attention', text, now_iso, hits=attention):
            summary['dispositions'] += 1

    life = _life_summary(state)
    if life:
        state['meta']['life_summary'] = life
        state['meta']['life_summary_at'] = now_iso
    self_state.save(root, state)
    return summary


def _maintain(root, now):
    summary = consolidate(root, now)
    proposals = []
    try:
        from self_repair import diagnose
        proposals = diagnose(root)
    except Exception:
        pass
    drive_energies = {}
    try:
        from drives import update as update_drives
        drive_energies = update_drives(root, now, repair_count=len(proposals))
    except Exception:
        pass
    new_goals, _state = [], None
    try:
        from intrinsic_goals import refresh as goal_refresh
        new_goals, _state = goal_refresh(root, now)
    except Exception:
        pass
    try:
        from inbox import post as inbox_post
        for goal in new_goals:
            inbox_post(root, 'goal', 'New intrinsic goal: ' + str(goal.get('text', ''))[:80],
                       '%s goal set by self-maintenance.' % goal.get('kind', ''),
                       key='goal-' + str(goal.get('key', '')))
        today = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        for proposal in proposals:
            if proposal.get('fixable'):
                inbox_post(root, 'attention', 'Self-repair available: ' + str(proposal.get('title', '')),
                           str(proposal.get('detail', ''))[:300],
                           key='repair-%s-%s' % (proposal.get('id', ''), today))
    except Exception:
        pass
    crystallised = dict(status='skipped')
    try:
        from subconscious import crystallise
        crystallised = crystallise(root, now)
    except Exception:
        pass
    digest = dict(status='skipped')
    try:
        from subconscious import summarize
        digest = summarize(root, now)
    except Exception:
        pass
    return dict(summary=summary,
                new_goals=[str(g.get('text', '')) for g in new_goals],
                repairs=[str(p.get('id', '')) for p in proposals],
                subconscious_crystallise=crystallised,
                subconscious=digest,
                drives=drive_energies)


def _stamp(root, now):
    try:
        state = self_state.load(root)
        state['meta']['last_maintenance'] = now
        self_state.save(root, state)
    except Exception:
        pass


def maybe_maintain(root, now=None):
    """Throttled maintenance for the idle scheduler tick. Never raises."""
    if not self_state.enabled():
        return None
    now = time.time() if now is None else now
    try:
        state = self_state.load(root)
        last = state.get('meta', {}).get('last_maintenance', 0)
        if type(last) in (int, float) and now - last < _INTERVAL_SECONDS:
            return None
    except Exception:
        pass
    try:
        result = _maintain(root, now)
    except Exception:
        return None
    _stamp(root, now)
    return result


def maintain_now(root, now=None):
    """Force one maintenance pass now (dashboard action). Never raises."""
    if not self_state.enabled():
        return dict(disabled=True)
    now = time.time() if now is None else now
    try:
        result = _maintain(root, now)
    except Exception:
        return dict(error='Maintenance failed; see dashboard logs.')
    _stamp(root, now)
    return result
