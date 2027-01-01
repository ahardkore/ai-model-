"""Persistent drives: the initiative layer beneath the goal queue.

Molly's Agency runs on drives — durable motivational signals that rise
with unfinished work and disorder, and decay back toward baseline when
things are quiet. This is Grove's bounded version: four drive energies
in ``[0, 1]`` kept in self-state meta (``meta['drives']``), updated
deterministically by consolidation from current signals, decaying
toward baseline with a 7-day half-life between updates.

- ``care`` — maintenance pressure: incomplete payload, blocked runner,
  outstanding self-repair proposals.
- ``completion`` — open-loop pressure: an experiment awaiting review,
  open threads, unfinished goals.
- ``curiosity`` — signal pressure: accumulated attention items or a
  repeated failure pattern worth a look.
- ``coherence`` — order pressure (inverted): high when the state files
  and inbox are clean, low while repairs are outstanding.

Drives modulate, never command: they scale generated goal priorities
and gate *curiosity* goals (a quiet system does not manufacture
errands), while health and unfinished goals — the ones that matter —
are always generated regardless of drive levels. The anti-rumination
budgets in intrinsic_goals.py apply unchanged on top. Energies are
shown in Activity so the modulation is auditable, not hidden mood.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import self_state

NAMES = ('care', 'completion', 'curiosity', 'coherence')
BASELINE = 0.5
_HALF_LIFE_DAYS = 7.0
_MOVE = 0.34  # fraction of the gap to target closed per update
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


def _clamp(value):
    try:
        energy = float(value)
    except (TypeError, ValueError):
        return BASELINE
    if energy != energy:  # NaN
        return BASELINE
    return max(0.0, min(1.0, energy))


def _stored(state):
    """(energies, updated_epoch) from meta, tolerating any malformed shape."""
    meta = state.get('meta') if isinstance(state, dict) else None
    drives = meta.get('drives') if isinstance(meta, dict) else None
    energies = {}
    updated = 0.0
    for name in NAMES:
        entry = drives.get(name) if isinstance(drives, dict) else None
        if isinstance(entry, dict):
            energies[name] = _clamp(entry.get('energy', BASELINE))
            stamp = entry.get('updated_at')
            if type(stamp) in (int, float) and stamp > updated:
                updated = float(stamp)
        else:
            energies[name] = BASELINE
    return energies, updated


def current(state, now=None):
    """Drive energies with decay toward baseline applied (read-only)."""
    now = time.time() if now is None else now
    energies, updated = _stored(state)
    if updated <= 0:
        return energies
    days = max(0.0, (now - updated) / 86400.0)
    if days <= 0:
        return energies
    factor = 0.5 ** (days / _HALF_LIFE_DAYS)
    return {name: BASELINE + (energy - BASELINE) * factor
            for name, energy in energies.items()}


def _targets(root, state, repair_count):
    base = Path(root) / 'improvement'
    latest = _read_json(base / 'latest.json')
    scheduler = _read_json(base / 'idle-scheduler.json')
    try:
        from grove_doctor import dashboard_summary
        payload_complete = dashboard_summary().get('payload_complete') is not False
    except Exception:
        payload_complete = True
    try:
        from inbox import public as inbox_public
        inbox = inbox_public(Path(root))
        attention = sum(1 for i in inbox.get('items', [])
                        if i.get('kind') == 'attention' and not i.get('read'))
        unread = inbox.get('unread', 0)
    except Exception:
        attention = unread = 0
    failures = any(str(d.get('key', '')).startswith('failures:')
                   for d in state.get('dispositions', []) if isinstance(d, dict))
    unfinished = any(g.get('kind') == 'unfinished'
                     and g.get('status') in ('queued', 'deferred')
                     for g in state.get('goals', []) if isinstance(g, dict))
    care = 0.9 if (not payload_complete
                   or scheduler.get('state') == 'needs_runner_setup'
                   or repair_count > 0) else 0.4
    if latest.get('state') in _AWAITING and latest.get('changed'):
        completion = 0.9
    elif state.get('threads') or unfinished:
        completion = 0.7
    else:
        completion = 0.35
    if attention >= 3 or failures:
        curiosity = 0.85
    elif unread:
        curiosity = 0.55
    else:
        curiosity = 0.35
    if repair_count > 0:
        coherence = 0.3
    elif attention >= 3:
        coherence = 0.55
    else:
        coherence = 0.9
    return dict(care=care, completion=completion,
                curiosity=curiosity, coherence=coherence)


def _write(state, energies, now):
    meta = state.get('meta')
    if not isinstance(meta, dict):
        meta = {}
        state['meta'] = meta
    meta['drives'] = {name: dict(energy=round(_clamp(energies[name]), 3),
                                 updated_at=now) for name in NAMES}
    meta['drives_updated_at'] = _iso(now)


def update(root, now=None, repair_count=0):
    """Move energies toward signal-derived targets; persist; return energies.

    Never raises: on any failure returns the current (decayed) energies.
    """
    now = time.time() if now is None else now
    state = self_state.load(root)
    try:
        energies = current(state, now)
        targets = _targets(root, state, repair_count)
        moved = {name: energies[name] + (targets[name] - energies[name]) * _MOVE
                 for name in NAMES}
        _write(state, moved, now)
        if self_state.save(root, state) is None:
            return energies
        return {name: round(_clamp(moved[name]), 3) for name in NAMES}
    except Exception:
        return current(state, now)


def nudge_state(state, now, **deltas):
    """Apply small deltas to stored energies in a state dict (unsaved)."""
    energies = current(state, now)
    for name, delta in deltas.items():
        if name in energies and type(delta) in (int, float):
            energies[name] = _clamp(energies[name] + float(delta))
    _write(state, energies, now)
    return energies


def public(root):
    """Dashboard snapshot: energies 0..1 plus last update stamp."""
    state = self_state.load(root)
    energies = current(state)
    result = {name: round(energies[name], 2) for name in NAMES}
    meta = state.get('meta') if isinstance(state.get('meta'), dict) else {}
    result['updated_at'] = str(meta.get('drives_updated_at', ''))[:40]
    return result
