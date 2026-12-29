"""Governed self-built helper tools: authored mid-task, proven by use, owner-revocable.

A tool is a small, self-contained Python module the drafting model proposes
while repairing an experiment. Grove validates it (bounded size, defines a
function, passes the same risky-symbol scan as a candidate, no eval/exec or
process/network primitives), stores it as a *proposed* tool, and copies it
into the experiment workspace under ``grove_tools/`` so candidate code may
import it. Tool code only ever runs inside the existing isolated test runner;
this module never executes tool code on the host.

Promotion mirrors learned skills: a tool becomes *active* (and is named in
future drafting prompts) only after successful recorded use on two distinct
UTC days. The owner can disable a tool at any time from the dashboard
(``toolRevoke``); a disabled tool is never suggested again.
"""
from datetime import date, datetime, timezone
import ast
import re

from autonomy_store import Store

CATEGORY = 'self-tool'
ID = re.compile(r'[a-z][a-z0-9_]{2,40}')
EXPERIMENT = re.compile(r'(\d{4}-\d{2}-\d{2})-[a-f0-9]{12}')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
LIMIT = 50
THRESHOLD = 2
MAX_SOURCE = 16384

def _text(value, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(not c.isprintable() for c in value):
        return None
    return ' '.join(value.split())


def _identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError('Tool names must be 3-41 lowercase letters, digits or underscores, starting with a letter.')
    return value


def _day(experiment_id=None, day=None):
    found = None
    if isinstance(experiment_id, str):
        match = EXPERIMENT.fullmatch(experiment_id)
        if match:
            try:
                date.fromisoformat(match.group(1))
                found = match.group(1)
            except ValueError:
                found = None
    if day is not None:
        if not isinstance(day, str) or not DAY.fullmatch(day):
            raise ValueError('Tool evidence day must be a UTC date.')
        try:
            date.fromisoformat(day)
        except ValueError:
            raise ValueError('Tool evidence day must be a UTC date.') from None
        if found is not None and found != day:
            raise ValueError('Tool evidence day does not match the experiment day.')
        found = day
    return found or datetime.now(timezone.utc).date().isoformat()


def validate_source(source):
    """Bounded structural checks; the static scan is not a security guarantee."""
    if not isinstance(source, str) or not source.strip() or len(source.encode('utf8')) > MAX_SOURCE:
        raise ValueError('Tool source must be nonempty text up to 16 KiB.')
    try:
        tree = ast.parse(source)
    except SyntaxError:
        raise ValueError('Tool source is not valid Python.') from None
    if not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in tree.body):
        raise ValueError('Tool source must define at least one top-level function.')
    from autonomy_policy import safety
    findings = safety({'tool.py': ''}, {'tool.py': source})['findings']
    if findings:
        raise ValueError('Tool source introduces risky Python operations; authors must keep helpers pure and bounded.')
    return source


def _store(root, readonly=False):
    return Store(root, readonly=readonly)


def _get(store, name):
    row = store.get(CATEGORY, name)
    return dict(row, id=name) if isinstance(row, dict) else None


def _put(store, name, previous, row):
    def data(value):
        return {key: item for key, item in value.items() if key != 'id'} if isinstance(value, dict) else None
    expected, payload = data(previous), data(row)
    if expected is not None:
        return store.compare_and_put(CATEGORY, name, expected, payload)
    with store.connect() as db:
        if db.execute('SELECT 1 FROM records WHERE category=? AND id=?', (CATEGORY, name)).fetchone():
            return False
        if db.execute('SELECT count(*) FROM records WHERE category=?', (CATEGORY,)).fetchone()[0] >= LIMIT:
            return False
        Store.write(db, CATEGORY, name, payload)
    return True


def _public(row):
    if not isinstance(row, dict):
        return None
    result = {}
    for key, maximum in (('id', 64), ('name', 64), ('purpose', 200), ('created', 10), ('updated', 10)):
        if isinstance(row.get(key), str):
            result[key] = row[key][:maximum]
    for key, choices in (('status', ('proposed', 'active', 'rejected', 'disabled')),):
        if isinstance(row.get(key), str) and row[key] in choices:
            result[key] = row[key]
    if isinstance(row.get('source'), str):
        result['source_chars'] = len(row['source'])
    observations = row.get('observations') if isinstance(row.get('observations'), list) else []
    result['uses'] = len(observations[:50])
    result['successful_days'] = len({obs['day'] for obs in observations[:50]
                                    if isinstance(obs, dict) and obs.get('outcome') == 'success'
                                    and isinstance(obs.get('day'), str) and DAY.fullmatch(obs['day'])})
    return result


def register(root, name, purpose, source, *, experiment_id=None, day=None):
    """Record a proposed tool after validation; never overwrites existing source."""
    identifier = _identifier(name)
    clean_purpose = _text(purpose, 160)
    if not clean_purpose:
        raise ValueError('Tool purpose must be bounded printable text up to 160 characters.')
    validate_source(source)
    evidence_day = _day(experiment_id, day)
    store = _store(root)
    existing = _get(store, identifier)
    if existing is not None:
        if existing.get('source') != source:
            raise ValueError('That tool name already exists with different source; choose a distinct name.')
        return _public(existing)
    row = dict(name=identifier, purpose=clean_purpose, source=source, status='proposed',
               created=evidence_day, updated=evidence_day,
               origin_experiment=experiment_id if isinstance(experiment_id, str) else None,
               observations=[])
    if not _put(store, identifier, None, row):
        existing = _get(store, identifier)
        if existing is None:
            raise ValueError('The self-built tool limit was reached; disable and remove an existing tool first.')
        return _public(existing)
    return _public(row)


def record_use(root, name, experiment_id, outcome, day=None):
    """Record one experiment outcome; promote after two distinct successful days."""
    identifier = _identifier(name)
    if outcome not in ('success', 'failure'):
        raise ValueError('Tool outcome must be success or failure.')
    evidence_day = _day(experiment_id, day)
    store = _store(root)
    while True:
        previous = _get(store, identifier)
        if not isinstance(previous, dict):
            raise ValueError('No recorded tool with that name.')
        row = dict(previous)
        observations = list(row.get('observations')) if isinstance(row.get('observations'), list) else []
        if isinstance(experiment_id, str) and any(obs.get('id') == experiment_id for obs in observations if isinstance(obs, dict)):
            return _public(previous)
        observations.append(dict(id=experiment_id if isinstance(experiment_id, str) else None,
                                 day=evidence_day, outcome=outcome))
        row['observations'] = observations[-50:]
        row['updated'] = evidence_day
        if row.get('status') == 'proposed':
            days = {obs['day'] for obs in row['observations'] if isinstance(obs, dict)
                    and obs.get('outcome') == 'success' and isinstance(obs.get('day'), str)}
            if len(days) >= THRESHOLD:
                row['status'] = 'active'
        if _put(store, identifier, previous, row):
            return _public(row)


def revoke(root, name):
    """Owner action: disable a tool so it is never suggested again."""
    identifier = _identifier(name)
    store = _store(root)
    while True:
        previous = _get(store, identifier)
        if not isinstance(previous, dict):
            raise ValueError('No recorded tool with that name.')
        row = dict(previous, status='disabled', updated=datetime.now(timezone.utc).date().isoformat())
        if _put(store, identifier, previous, row):
            return _public(row)


def rows(root):
    return _store(root, readonly=True).rows(CATEGORY, 1000)


def active(root):
    return [dict(name=row['name'][:64], purpose=row['purpose'][:160])
            for row in sorted(rows(root), key=lambda row: row.get('id', ''))
            if isinstance(row.get('name'), str) and ID.fullmatch(row['name'])
            and row.get('status') == 'active' and isinstance(row.get('purpose'), str)][:LIMIT]


def guidance(root, limit=400):
    """Bounded advisory catalog text for drafting prompts; active tools only."""
    try:
        tools = active(root)
    except (OSError, ValueError, TypeError):
        return ''
    if not tools:
        return ''
    prefix = 'Self-built tools (advisory; they run only inside the isolated test runner): '
    text = prefix + '; '.join(row['name'] + ' — ' + row['purpose'] for row in tools)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit('; ', 1)[0]
    return cut if len(cut) > len(prefix) else text[:limit]


def snapshot(root):
    public = [_public(row) for row in rows(root) if isinstance(row, dict) and isinstance(row.get('id'), str)]
    public.sort(key=lambda row: row['id'])
    return dict(active=sum(row.get('status') == 'active' for row in public),
                proposed=sum(row.get('status') == 'proposed' for row in public),
                tools=public[:LIMIT])
