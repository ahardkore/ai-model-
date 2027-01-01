"""Persistent self-state: the continuity layer beneath Grove's sessions.

Grove used to start every chat as a stranger with good files: history
and settings persisted, but nothing carried a *self* across restarts.
This module is that carried self:

- ``identity`` — a small frozen self-context (who Grove is, how it
  should carry itself). Bounded, stable, injected into chat prompts.
- ``commitments`` — promises recorded by the operator/system that stay
  open until explicitly kept, broken, or released.
- ``dispositions`` — learned tendencies distilled by consolidation
  (e.g. recurring failure patterns), with hit counts.
- ``threads`` — unfinished loops worth resuming (reviews pending,
  runner missing), keyed so they update instead of duplicating.
- ``goals`` — the intrinsic goal queue (see intrinsic_goals.py).
- ``episodes`` — one-line distilled outcomes of past work.

Stored at ``<root>/improvement/self.json`` beside the scheduler state,
written atomically, with the last-good copy kept at ``self.json.bak``.
A corrupt primary is recovered from the backup on load; if both are
unreadable they are quarantined (``*.corrupt-<stamp>``) and a fresh
default state is returned — the system re-coheres from backup rather
than dying. ``GROVE_SELF_STATE=off`` disables the layer entirely.

Carry-forward here is context-level, deliberately: Grove's runtimes
(Ollama, llama.cpp, LAMQ) do not expose portable KV-cache tensors
across processes, so continuity rides on the frozen self-context that
is injected into chat instead of on raw cache state. (Within a running
server, keep-alive already preserves the live KV between turns.)
"""
import json
import os
import secrets
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_MAX_FILE = 256 * 1024
_CORE_MAX = 2400
_COMMITMENTS_KEEP = 60
_DISPOSITIONS_MAX = 24
_THREADS_MAX = 24
_GOALS_HARD_MAX = 24
_EPISODES_MAX = 50
_STATUSES = ('open', 'kept', 'broken', 'released')

DEFAULT_IDENTITY = (
    'You are Grove, a locally hosted assistant run by your operator on '
    'their own hardware. You persist across sessions: the commitments, '
    'threads and dispositions carried below are yours. Keep the '
    'commitments you record, surface unfinished work instead of '
    'dropping it, and say plainly when your memory is missing rather '
    'than inventing continuity you do not have.'
)


def enabled():
    """False only when GROVE_SELF_STATE explicitly disables the layer."""
    return os.environ.get('GROVE_SELF_STATE', '').strip().lower() not in (
        'off', '0', 'false', 'no', 'disabled')


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _paths(root):
    base = Path(root) / 'improvement'
    return base / 'self.json', base / 'self.json.bak'


def _parse(path):
    if path.stat().st_size > _MAX_FILE:
        raise ValueError('self-state file too large')
    data = json.loads(path.read_text(encoding='utf8'))
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('not a self-state file')
    return data


def _clean_list(items, cap, newest_first=True):
    cleaned = [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    if newest_first:
        cleaned.sort(key=lambda i: str(i.get('at', '')), reverse=True)
    return cleaned[:cap]


def _normalize(state):
    if not isinstance(state, dict):
        state = {}
    now = _now()
    identity = state.get('identity')
    if not isinstance(identity, str) or not identity.strip():
        identity = DEFAULT_IDENTITY
    identity = identity.strip()[:_CORE_MAX]

    commitments = []
    for item in _clean_list(state.get('commitments'), _COMMITMENTS_KEEP):
        text = str(item.get('text', '')).strip()
        if not text:
            continue
        status = item.get('status') if item.get('status') in _STATUSES else 'open'
        commitments.append(dict(
            id=str(item.get('id') or '%d-%s' % (int(time.time() * 1000), secrets.token_hex(3))),
            text=text[:200], at=str(item.get('at') or now), status=status))
    if len(commitments) > _COMMITMENTS_KEEP:  # drop oldest resolved first
        open_items = [c for c in commitments if c['status'] == 'open']
        closed = [c for c in commitments if c['status'] != 'open']
        commitments = (open_items + closed)[:_COMMITMENTS_KEEP]

    dispositions = []
    for item in _clean_list(state.get('dispositions'), _DISPOSITIONS_MAX):
        if item.get('key') and str(item.get('text', '')).strip():
            try:
                hits = int(item.get('hits', 1))
            except (TypeError, ValueError):
                hits = 1
            dispositions.append(dict(key=str(item['key'])[:80], text=str(item['text'])[:240],
                                     at=str(item.get('at') or now), hits=max(1, hits)))

    threads = []
    for item in _clean_list(state.get('threads'), _THREADS_MAX):
        if item.get('key') and str(item.get('text', '')).strip():
            threads.append(dict(key=str(item['key'])[:80], text=str(item['text'])[:240],
                                at=str(item.get('at') or now)))

    goals = [g for g in _clean_list(state.get('goals'), _GOALS_HARD_MAX * 2)
             if g.get('id') and g.get('key')]
    if len(goals) > _GOALS_HARD_MAX:
        active = [g for g in goals if g.get('status') in ('queued', 'deferred')]
        closed = [g for g in goals if g.get('status') not in ('queued', 'deferred')]
        goals = (active + closed)[:_GOALS_HARD_MAX]

    episodes = []
    for item in _clean_list(state.get('episodes'), _EPISODES_MAX):
        if item.get('key') and str(item.get('text', '')).strip():
            episodes.append(dict(key=str(item['key'])[:80], text=str(item['text'])[:240],
                                 at=str(item.get('at') or now)))

    created = state.get('created_at') if isinstance(state.get('created_at'), str) else now
    meta = state.get('meta') if isinstance(state.get('meta'), dict) else {}
    return dict(version=1, identity=identity, commitments=commitments,
                dispositions=dispositions, threads=threads, goals=goals,
                episodes=episodes, meta=meta, created_at=created, updated_at=now)


def _default():
    return _normalize({})


def _quarantine(paths):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    for path in paths:
        try:
            if path.is_file():
                path.rename(path.with_name(path.name + '.corrupt-' + stamp))
        except OSError:
            pass


def load(root):
    """Self-state dict; recovers from .bak; fresh default if both bad.

    Never raises. Read-only callers get the recovered view without
    rewriting anything (except quarantining two unreadable files).
    """
    primary, backup = _paths(root)
    for candidate in (primary, backup):
        try:
            return _normalize(_parse(candidate))
        except Exception:
            continue
    existed = primary.is_file() or backup.is_file()
    if existed:
        _quarantine([p for p in (primary, backup) if p.is_file()])
    return _default()


def _atomic_write(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.self-')
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
        os.replace(tmp, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def save(root, state):
    """Persist state atomically, keeping the last-good .bak. Never raises."""
    try:
        state = _normalize(state)
        primary, backup = _paths(root)
        primary.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            _parse(primary)
            _atomic_write(backup, primary.read_bytes())
        except Exception:
            pass  # No valid current primary to preserve; .bak stays as-is.
        _atomic_write(primary, json.dumps(state, indent=2).encode('utf8'))
        return state
    except Exception:
        return None


def ensure(root):
    """Load and persist a default state when nothing readable exists."""
    primary, backup = _paths(root)
    if primary.is_file() or backup.is_file():
        return load(root)
    return save(root, _default()) or _default()


def add_commitment(root, text):
    """Record an open commitment (deduped by text). Never raises."""
    try:
        text = str(text).replace('\n', ' ').strip()[:200]
        if not text:
            return None
        state = load(root)
        for item in state['commitments']:
            if item['status'] == 'open' and item['text'] == text:
                return item
        item = dict(id='%d-%s' % (int(time.time() * 1000), secrets.token_hex(4)),
                    text=text, at=_now(), status='open')
        state['commitments'].insert(0, item)
        return item if save(root, state) else None
    except Exception:
        return None


def resolve_commitment(root, commitment_id, status):
    """Mark a commitment kept/broken/released. Never raises."""
    try:
        if status not in ('kept', 'broken', 'released'):
            return None
        state = load(root)
        for item in state['commitments']:
            if item['id'] == commitment_id:
                item['status'] = status
                return item if save(root, state) else None
        return None
    except Exception:
        return None


def chat_preamble(root, budget=4000):
    """Bounded frozen self-context for chat injection; '' when disabled."""
    if not enabled():
        return ''
    try:
        state = load(root)
    except Exception:
        return ''
    lines = ['[Carried self-state from your persistent memory across sessions. '
             'These are yours: keep them, resume them, and mention them when relevant.]',
             'Identity: ' + state['identity']]
    meta = state.get('meta') if isinstance(state.get('meta'), dict) else {}
    life = str(meta.get('life_summary', '')).strip()
    if life:
        lines.append('Carried history: ' + life[:300])
    open_commitments = [c for c in state['commitments'] if c['status'] == 'open'][:6]
    if open_commitments:
        lines.append('Open commitments:')
        lines.extend('- ' + c['text'] for c in open_commitments)
    dispositions = sorted(state['dispositions'], key=lambda d: (-d['hits'], d['at']), reverse=True)[:6]
    if dispositions:
        lines.append('Learned dispositions:')
        lines.extend('- (%s) %s' % (('learned x%d' % d['hits']) if d['hits'] > 1 else 'learned', d['text'])
                     for d in dispositions)
    if state['threads']:
        lines.append('Open threads:')
        lines.extend('- ' + t['text'] for t in state['threads'][:4])
    if state['episodes']:
        lines.append('Recent episodes:')
        lines.extend('- ' + e['text'] for e in state['episodes'][:3])
    return '\n'.join(lines)[:budget]


def public(root):
    """Dashboard snapshot shape: bounded, display-only fields."""
    primary, backup = _paths(root)
    state = load(root)
    open_commitments = [c for c in state['commitments'] if c['status'] == 'open']
    active_goals = [g for g in state.get('goals', []) if g.get('status') in ('queued', 'deferred')]
    return dict(
        exists=primary.is_file() or backup.is_file(),
        updated_at=state.get('updated_at', ''),
        identity=str(state.get('identity', ''))[:400],
        commitments=[dict(id=c['id'], text=c['text'], at=c['at']) for c in open_commitments[:10]],
        commitments_open=len(open_commitments),
        threads=[dict(key=t['key'], text=t['text'], at=t['at']) for t in state['threads'][:10]],
        dispositions=[dict(key=d['key'], text=d['text'], hits=d['hits'], at=d['at'])
                      for d in state['dispositions'][:8]],
        goals=[dict(id=str(g.get('id', '')), key=str(g.get('key', '')), kind=str(g.get('kind', '')),
                    text=str(g.get('text', ''))[:240], status=str(g.get('status', '')),
                    priority=g.get('priority', 0), attempts=g.get('attempts', 0))
               for g in active_goals[:12]],
        episodes_count=len(state['episodes']),
    )
