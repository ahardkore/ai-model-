"""Dashboard inbox for scheduled-work outcomes and attention items.

The idle scheduler posts here when a run finishes (completed, failed,
timed out, interrupted) and when it needs the owner's attention (test
runner missing, scheduler configuration error). Items persist in
``improvement/inbox.json`` beside the scheduler state, newest first,
capped at 50. Posting is keyed so repeated ticks update one item
instead of spamming; every mutation is atomic and fail-silent —
scheduling must never break because notification did.
"""
import json
import os
import secrets
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_MAX_FILE = 256 * 1024
_MAX_ITEMS = 50
_TITLE = 120
_DETAIL = 300


def _path(root):
    return Path(root) / 'improvement' / 'inbox.json'


def load(root):
    """All inbox items, newest first; [] on any problem."""
    try:
        path = _path(root)
        if path.stat().st_size > _MAX_FILE:
            return []
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)][: _MAX_ITEMS]


def _save(root, items):
    path = _path(root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.inbox-')
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as output:
            json.dump(items[:_MAX_ITEMS], output)
        os.replace(tmp, path)
        path.chmod(0o600)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _clean(value, limit):
    return str(value).replace('\n', ' ').replace('\r', ' ').strip()[:limit]


def post(root, kind, title, detail='', *, key=None):
    """Add or refresh an item; return it, or None on any failure."""
    try:
        items = load(root)
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        existing = next((i for i in items if key and i.get('key') == key), None)
        if existing is not None:
            existing.update(kind=str(kind)[:40], title=_clean(title, _TITLE),
                            detail=_clean(detail, _DETAIL), at=now, read=False)
            items.remove(existing)
            items.insert(0, existing)
            item = existing
        else:
            item = dict(id='%d-%s' % (int(time.time() * 1000), secrets.token_hex(4)),
                        key=key, kind=str(kind)[:40], title=_clean(title, _TITLE),
                        detail=_clean(detail, _DETAIL), at=now, read=False)
            items.insert(0, item)
        _save(root, items)
        return item
    except Exception:
        return None


def unread_count(root):
    return sum(1 for item in load(root) if item.get('read') is not True)


def mark_read(root, ids=None):
    """Mark items read (all, or the given ids); return remaining unread."""
    try:
        items = load(root)
        changed = False
        for item in items:
            if ids is None or item.get('id') in ids:
                if item.get('read') is not True:
                    item['read'] = True
                    changed = True
        if changed:
            _save(root, items)
        return sum(1 for item in items if item.get('read') is not True)
    except Exception:
        return unread_count(root)


def public(root, limit=20):
    """Snapshot shape for the dashboard: newest items + unread count."""
    items = load(root)
    return dict(items=[dict(id=str(i.get('id', '')), kind=str(i.get('kind', '')),
                             title=str(i.get('title', ''))[:_TITLE],
                             detail=str(i.get('detail', ''))[:_DETAIL],
                             at=str(i.get('at', '')), read=i.get('read') is True)
                       for i in items[:limit]],
                unread=sum(1 for i in items if i.get('read') is not True))
