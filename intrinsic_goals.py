"""Intrinsic goal queue: work Grove sets for itself between prompts.

Three kinds of self-generated goals, all deterministic (no model calls):

- ``health`` — checks with known resolutions: incomplete worker
  payload, idle work blocked on a test runner. Auto-resolved when the
  underlying condition clears.
- ``unfinished`` — open loops from the evidence spine: experiments
  awaiting owner review. Never auto-dropped; only the owner (or the
  experiment resolving elsewhere) closes these.
- ``curiosity`` — bounded prompts to look into accumulated signals:
  unread attention items, repeated failure patterns. At most one
  queued at a time.

Anti-rumination is structural, not aspirational: at most 12 active
goals, at most 4 brand-new goals per day, a 24 h cooldown after any
deferral, habituation (a goal key regenerated 3 times across its life
is retired), and health/curiosity goals are dropped after 2 deferrals
instead of nagging forever. Goals are proposals the owner disposes
(done/deferred/dismissed in the dashboard); the queue never executes
anything by itself. Stored inside self.json (see self_state.py).
"""
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import self_state

MAX_ACTIVE = 12
DAILY_NEW_MAX = 4
MAX_ATTEMPTS = 2
UNFINISHED_MAX_ATTEMPTS = 5
COOLDOWN_SECONDS = 24 * 3600
REOPEN_AFTER_SECONDS = 7 * 24 * 3600
HABITUATION_LIMIT = 3
_AWAITING = ('awaiting_review', 'needs_permission', 'review_changes_requested')


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec='seconds')


def _read_json(path, cap=1024 * 1024):
    try:
        if path.stat().st_size > cap:
            return {}
        data = json.loads(path.read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _signals(root):
    base = Path(root) / 'improvement'
    latest = _read_json(base / 'latest.json')
    scheduler = _read_json(base / 'idle-scheduler.json')
    try:
        from grove_doctor import dashboard_summary
        summary = dashboard_summary()
    except Exception:
        summary = {}
    try:
        from inbox import public as inbox_public
        inbox = inbox_public(Path(root))
        attention_unread = sum(1 for i in inbox.get('items', [])
                               if i.get('kind') == 'attention' and not i.get('read'))
    except Exception:
        attention_unread = 0
    return dict(latest=latest, scheduler=scheduler,
                payload_complete=summary.get('payload_complete') is not False,
                payload_missing=summary.get('payload_missing') or [],
                attention_unread=attention_unread)


def _experiment_id(latest):
    identifier = latest.get('experiment_id')
    if isinstance(identifier, str) and identifier:
        return identifier
    return Path(str(latest.get('workspace', ''))).parent.name


def _find(state, key):
    return next((g for g in state.get('goals', []) if g.get('key') == key), None)


def _active_count(state):
    return sum(1 for g in state.get('goals', []) if g.get('status') in ('queued', 'deferred'))


def _counts(meta):
    counts = meta.get('goal_key_counts')
    if not isinstance(counts, dict):
        counts = {}
        meta['goal_key_counts'] = counts
    while len(counts) > 100:
        counts.pop(next(iter(counts)))
    return counts


def _daily(meta, now, today):
    if meta.get('goals_day') != today:
        meta['goals_day'] = today
        meta['goals_today'] = 0
    return meta


def _make_goal(key, kind, text, priority, now):
    return dict(id='%d-%s' % (int(now * 1000), secrets.token_hex(4)), key=key, kind=kind,
                text=text[:240], priority=priority, attempts=0, status='queued',
                created_at=_iso(now), created_epoch=now, last_tried=0,
                retry_at=0, closed_at=0)


def _generate(state, key, kind, text, priority, now, day, new_goals):
    """Create or reopen a goal under the anti-rumination budgets."""
    existing = _find(state, key)
    meta = state['meta']
    counts = _counts(meta)
    if existing is not None:
        if existing.get('status') in ('queued', 'deferred'):
            return
        # Closed before: habituate. Regenerate only rarely and only
        # while this key has not been generated HABITUATION_LIMIT times.
        if counts.get(key, 0) >= HABITUATION_LIMIT:
            return
        if now - float(existing.get('closed_at') or 0) < REOPEN_AFTER_SECONDS:
            return
        if _daily(meta, now, day).get('goals_today', 0) >= DAILY_NEW_MAX:
            return
        existing.update(status='queued', attempts=0, priority=priority,
                        last_tried=0, retry_at=0, closed_at=0,
                        created_at=_iso(now), created_epoch=now)
        counts[key] = counts.get(key, 0) + 1
        meta['goals_today'] = meta.get('goals_today', 0) + 1
        new_goals.append(existing)
        return
    if kind != 'unfinished' and _active_count(state) >= MAX_ACTIVE:
        return
    if _daily(meta, now, day).get('goals_today', 0) >= DAILY_NEW_MAX:
        return
    goal = _make_goal(key, kind, text, priority, now)
    state.setdefault('goals', []).append(goal)
    counts[key] = counts.get(key, 0) + 1
    meta['goals_today'] = meta.get('goals_today', 0) + 1
    new_goals.append(goal)


def refresh(root, now=None):
    """Generate/auto-resolve goals from current signals. Returns (new_goals, state).

    Never raises; on any failure returns ([], last loaded state).
    """
    now = time.time() if now is None else now
    day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
    state = self_state.load(root)
    new_goals = []
    try:
        sig = _signals(root)
        energies = {}
        try:
            from drives import current as drive_current
            energies = drive_current(state, now)
        except Exception:
            energies = {}
        goals = state.setdefault('goals', [])
        latest = sig['latest']
        latest_id = _experiment_id(latest)
        launched = sig['scheduler'].get('launched')

        # Auto-resolve health/unfinished goals whose condition cleared.
        for goal in goals:
            if goal.get('status') not in ('queued', 'deferred'):
                continue
            key = goal.get('key', '')
            resolved = False
            if key == 'health-payload' and sig['payload_complete']:
                resolved = True
            elif key == 'health-runner' and type(launched) in (int, float) \
                    and launched > float(goal.get('created_epoch') or 0):
                resolved = True
            elif key.startswith('unfinished-'):
                expid = key[len('unfinished-'):]
                if latest_id != expid or latest.get('state') not in _AWAITING:
                    resolved = True
            if resolved:
                goal.update(status='done', closed_at=now)

        if not sig['payload_complete']:
            missing = ', '.join(sig['payload_missing'][:3]) or 'some files'
            _generate(state, 'health-payload', 'health',
                      'Restore missing Grove files (payload incomplete: %s).' % missing,
                      4 if energies.get('care', 0.5) >= 0.8 else 3, now, day, new_goals)
        if sig['scheduler'].get('state') == 'needs_runner_setup':
            _generate(state, 'health-runner', 'health',
                      'Give idle work a test runner: configure the local Docker '
                      'image or enroll a worker for offload.',
                      4 if energies.get('care', 0.5) >= 0.8 else 3, now, day, new_goals)
        if latest.get('state') in _AWAITING and latest.get('changed') and latest_id:
            goal_text = str(latest.get('goal') or latest_id)[:110]
            _generate(state, 'unfinished-' + latest_id, 'unfinished',
                      'Review the proposed change from experiment %s: %s' % (latest_id, goal_text),
                      4 if energies.get('completion', 0.5) >= 0.8 else 3, now, day, new_goals)
        curiosity_active = any(g.get('kind') == 'curiosity'
                               and g.get('status') in ('queued', 'deferred') for g in goals)
        if not curiosity_active and energies.get('curiosity', 0.5) >= 0.45 \
                and sig['attention_unread'] >= 3:
            _generate(state, 'curiosity-inbox', 'curiosity',
                      'Review the accumulated attention items in the inbox and clear what is stale.',
                      2 if energies.get('curiosity', 0.5) >= 0.7 else 1, now, day, new_goals)
            curiosity_active = bool(new_goals)
        if not curiosity_active and energies.get('curiosity', 0.5) >= 0.45:
            for disp in state.get('dispositions', []):
                if str(disp.get('key', '')).startswith('failures:'):
                    _generate(state, 'curiosity-failures', 'curiosity',
                              'Look into the repeated failure pattern: %s' % str(disp.get('text', ''))[:150],
                              2 if energies.get('curiosity', 0.5) >= 0.7 else 1, now, day, new_goals)
                    break
        saved = self_state.save(root, state)
        return new_goals, saved or state
    except Exception:
        return [], state


def disposition(root, goal_id, action):
    """Owner disposition: done | deferred (cooldown, habituation) | dismissed."""
    if action not in ('done', 'deferred', 'dismissed'):
        raise ValueError('Unknown goal disposition: %s' % action)
    now = time.time()
    state = self_state.load(root)
    for goal in state.get('goals', []):
        if goal.get('id') != goal_id:
            continue
        if action in ('done', 'dismissed'):
            goal.update(status=action, closed_at=now)
        else:
            goal['attempts'] = int(goal.get('attempts', 0)) + 1
            goal['last_tried'] = now
            goal['retry_at'] = now + COOLDOWN_SECONDS
            if goal.get('kind') == 'unfinished':
                goal['priority'] = 1 if goal['attempts'] >= UNFINISHED_MAX_ATTEMPTS \
                    else max(1, int(goal.get('priority', 3)) - 1)
                goal['status'] = 'deferred'
            elif goal['attempts'] >= MAX_ATTEMPTS:
                goal.update(status='dropped', closed_at=now)
            else:
                goal['priority'] = max(0, int(goal.get('priority', 1)) - 1)
                goal['status'] = 'deferred'
        try:
            from drives import nudge_state
            nudge_state(state, now,
                        completion=0.05 if action == 'done' else -0.05 if action == 'deferred' else 0.0,
                        coherence=0.03 if action == 'done' else 0.0)
        except Exception:
            pass
        saved = self_state.save(root, state)
        if saved is None:
            raise ValueError('Could not persist the goal disposition.')
        return goal
    raise ValueError('Unknown goal: %s' % goal_id)
