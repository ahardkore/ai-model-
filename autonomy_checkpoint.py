"""Private, bounded stage journal for cooperative experiment resume; never replays unknown work."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

from cluster_setup import private_json
from autonomy_store import digest

SCHEMA = 1
MAX_BYTES = 4*1024*1024
ID = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-f0-9]{12}\Z')


def _safe(path):
    path = Path(path)
    if path.is_symlink() or (path.exists() and (not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode) or path.stat(follow_symlinks=False).st_nlink != 1)):
        raise ValueError('Checkpoint is not a private regular file.')
    return path


def _read(path):
    path = _safe(path)
    if not path.exists():
        return None
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('Checkpoint exceeds its size bound.')
    with path.open('rb') as stream:
        data = json.loads(stream.read(MAX_BYTES+1))
    if (not isinstance(data, dict) or type(data.get('schema')) is not int or data.get('schema') != SCHEMA or not isinstance(data.get('stages'), dict) or
            not isinstance(data.get('fingerprint'), str) or not re.fullmatch(r'[a-f0-9]{64}',data['fingerprint']) or
            not isinstance(data.get('experiment_id'), str) or not ID.fullmatch(data['experiment_id'])):
        raise ValueError('Unsupported or invalid checkpoint.')
    if len(data['stages'])>100 or any(not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',key) or
            not isinstance(row,dict) or row.get('status')!='complete' or 'value' not in row or
            (row.get('direction') is not None and not isinstance(row['direction'],str)) for key,row in data['stages'].items()):
        raise ValueError('Invalid checkpoint stages.')
    inflight=data.get('inflight')
    if inflight is not None and (not isinstance(inflight,dict) or not isinstance(inflight.get('stage'),str) or
            not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',inflight['stage'])):
        raise ValueError('Invalid in-flight checkpoint.')
    return data


def fingerprint(source, task, plan, runner=None):
    from improvement_planner import source_digest
    cluster=plan.get('cluster') or {}
    inventory=None
    if cluster.get('tests'):
        from cluster_client import load_inventory
        inventory_path=Path(cluster['inventory'])
        if not inventory_path.is_absolute():
            inventory_path=Path(plan.get('_config_root',source))/inventory_path
        inventory=digest(load_inventory(inventory_path))
    from autonomy_policy import task_policy
    kind,mode=task_policy(task)
    runner_identity='static-v1' if mode=='static' and not task.get('heldout') else 'cluster' if cluster.get('tests') and not runner else runner or os.environ.get('GROVE_CODE_TEST_IMAGE','')
    scope_task={key:value for key,value in task.items() if key not in ('goal','owner_goal','owner_priority','acceptance_criteria','configured_task_id')}
    return digest(dict(source=source_digest(source, task), task=scope_task, runner=runner_identity, python=list(sys.version_info[:3]),
                       workflow=task.get('task_type', 'coding'), evidence=plan.get('evidence_workflow', False),
                       repetitions=plan.get('benchmark_repetitions', 3), max_attempts=plan.get('max_attempts', 1),
                       cluster=inventory, model=plan.get('model'), review_model=plan.get('review_model'),
                       routing=plan.get('routing_models'), requirements=task.get('requirements',{}),
                       coding_plan=plan.get('coding_plan',True), retry=plan.get('retry_transient',True),
                       task_limits=plan.get('task_limits',{}), max_diff_lines=plan.get('max_diff_lines',0),
                       model_memory=plan.get('model_min_memory_bytes',0),review_memory=plan.get('review_model_min_memory_bytes',0)))


def find(root, identifier=None):
    root = Path(root)
    if identifier and identifier != 'latest':
        if not ID.fullmatch(identifier):
            raise ValueError('Use an exact experiment ID or latest.')
        folder = root/identifier
    else:
        path = root/'latest.json'
        if not path.exists() or path.is_symlink():
            return None
        try:
            with path.open('rb') as stream:
                raw=stream.read(1024*1024+1)
            if len(raw)>1024*1024:
                return None
            latest = json.loads(raw)
            if not isinstance(latest, dict) or not isinstance(latest.get('experiment_id'), str) or not ID.fullmatch(latest['experiment_id']):
                return None
            folder = root/latest['experiment_id']
        except (OSError, ValueError):
            return None
    if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root.resolve():
        return None
    try:
        report_path = _safe(folder/'report.json')
        if not report_path.exists() or report_path.stat().st_size > 1024*1024:
            return None
        report = json.loads(report_path.read_text(encoding='utf8'))
        data = _read(folder/'checkpoint.json')
        if not isinstance(report, dict) or not data or data.get('experiment_id') != folder.name:
            return None
        return folder, report, data
    except (OSError, ValueError):
        return None


class Checkpoint:
    def __init__(self, folder, identifier, identity, data=None):
        self.folder = Path(folder)
        self.path = self.folder/'checkpoint.json'
        self.data = data or dict(schema=SCHEMA, experiment_id=identifier, fingerprint=identity, stages={}, inflight=None)
        if self.data.get('fingerprint') != identity:
            raise ValueError('Checkpoint belongs to a different source, task or runner.')
        self.reused = []
        if data is None:
            self.save()

    def save(self):
        if self.path.is_symlink():
            raise ValueError('Checkpoint must not be a symlink.')
        raw = json.dumps(self.data, allow_nan=False, separators=(',', ':')).encode('utf8')
        if len(raw) > MAX_BYTES:
            raise ValueError('Checkpoint exceeds its size bound; use a smaller task.')
        private_json(self.path, self.data)

    def run(self, key, operation, *, kind=None, budget=None, direction=None):
        from autonomy_control import OwnerPaused
        from autonomy_runtime import BudgetExhausted
        if not isinstance(key, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', key):
            raise ValueError('Invalid checkpoint stage.')
        row = self.data['stages'].get(key)
        if isinstance(row, dict) and row.get('status') == 'complete' and row.get('direction') == direction:
            self.reused.append(key)
            return row['value']
        if self.data.get('inflight') and self.data['inflight'].get('stage') != key:
            raise ValueError('A different operation is marked in flight; inspect it before resuming.')
        if self.data.get('inflight') and self.data['inflight'].get('stage') == key and self.data.get('inflight',{}).get('kind') == 'model_stages':
            raise ValueError('An external model operation is still marked in flight; inspect it before replaying.')
        if budget:
            budget.check(kind)
        self.data['inflight'] = dict(stage=key, started=datetime.now(timezone.utc).isoformat(), kind=kind)
        self.save()
        started=time.monotonic()
        try:
            value = operation()
        except (OwnerPaused, BudgetExhausted):
            self.data['inflight'] = None
            self.save()
            raise
        except BaseException:
            # Unknown external completion is never replayed automatically.
            raise
        self.data['stages'][key] = dict(status='complete', value=value, direction=direction,
                                         duration_seconds=round(time.monotonic()-started,6), finished=datetime.now(timezone.utc).isoformat())
        self.data['inflight'] = None
        self.save()
        return value

    def invalidate_candidate(self):
        for key in list(self.data['stages']):
            if key.startswith(('draft','repair','candidate','review','heldout-candidate','reproduction-candidate')):
                self.data['stages'].pop(key, None)
        self.save()

    def public(self, state=None):
        resumable=not bool(self.data.get('inflight')) and (state is None or state in ('paused','yielded','running','interrupted'))
        return dict(schema=SCHEMA, resumable=resumable,
                    completed=sorted(key for key, row in self.data['stages'].items() if row.get('status') == 'complete'),
                    inflight=self.data.get('inflight'), reused=self.reused[-30:])


def resumable(root, source, tasks, plan, identifier=None, runner=None):
    match = find(root, identifier)
    if not match:
        return None
    folder, report, data = match
    if report.get('state') not in ('paused', 'yielded', 'running', 'interrupted') or data.get('inflight'):
        return None
    if report.get('state') == 'running' and report.get('finished'):
        return None
    from improvement_planner import task_id
    for task in tasks:
        configured = task.get('configured_task_id') or task_id({key:value for key,value in task.items() if key not in ('owner_goal','owner_priority','acceptance_criteria','configured_task_id')})
        same = (task_id(task) == report.get('task_id') or
                (report.get('owner_goal') and task.get('owner_goal') == report['owner_goal']) or
                (report.get('configured_task_id') and configured == report['configured_task_id']))
        if not same:
            continue
        if (task.get('owner_goal') and report.get('owner_goal') == task['owner_goal'] and
                (report.get('goal') is not None and report['goal'] != task.get('goal') or
                 report.get('configured_task_id') and task.get('configured_task_id') and report['configured_task_id'] != task['configured_task_id'])):
            continue
        try:
            if fingerprint(source, task, plan, runner) == data.get('fingerprint'):
                return folder, report, data, task
        except (OSError, ValueError):
            return None
    return None
