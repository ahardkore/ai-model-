"""Resource accounting, repeat measurements, routing and scoped maintenance."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import statistics
import time

from autonomy_store import Store, digest


DEFAULT_LIMITS = dict(runtime_seconds=3600, model_calls=24, storage_bytes=268435456, workers=1)


class BudgetExhausted(ValueError):
    pass


class Resources:
    def __init__(self, root, limits=None):
        self.root = Path(root)
        self.store = Store(root)
        if limits is not None and not isinstance(limits,dict):raise ValueError('Budgets must be an object')
        self.limits = dict(DEFAULT_LIMITS, **(limits or {}))
        if set(self.limits)!=set(DEFAULT_LIMITS):raise ValueError('Unknown resource budget')
        for key in ('runtime_seconds','model_calls','storage_bytes','workers'):
            if type(self.limits[key]) is not int or self.limits[key]<1:raise ValueError('Resource budgets must be positive integers')
        if self.limits['workers']!=1:raise ValueError('This coordinator supports one worker operation at a time')
        self.started = time.monotonic()

    def storage(self):
        size = 0
        count = 0
        for directory, folders, files in os.walk(self.root, followlinks=False):
            folders[:] = [name for name in folders if not (Path(directory)/name).is_symlink()]
            for name in files:
                count += 1
                if count > 20000:
                    raise BudgetExhausted('Autonomy storage scan limit reached; owner retention required')
                path = Path(directory)/name
                if not path.is_symlink():
                    size += path.stat().st_size
                if size > self.limits['storage_bytes']:
                    raise BudgetExhausted('Autonomy storage budget exhausted; owner retention required')
        return size

    def reserve(self, kind):
        self.storage()
        if time.monotonic()-self.started >= self.limits['runtime_seconds']:
            raise BudgetExhausted('Autonomy runtime deadline exhausted')
        # Charge conservative operation time reservations before starting. These
        # are admission units, not measured CPU time or an OS storage quota.
        charges = dict(runtime_seconds=240, model_calls=1) if kind == 'model' else dict(runtime_seconds=35)
        try:
            return self.store.reserve(self.limits, **charges)
        except ValueError as error:
            raise BudgetExhausted(str(error)) from None

    def usage(self):
        day = datetime.now(timezone.utc).date().isoformat()
        return dict(reserved=self.store.get('budget', day) or {}, storage_bytes=self.storage(),
                    elapsed_seconds=time.monotonic()-self.started, worker_concurrency_limit=1)



def guarded_tests(test, resources, state, image_id=None):
    """Recheck owner/idle state before *every* test, including repeat samples."""
    def run(workspace):
        from autonomy_control import checkpoint
        checkpoint(state)
        resources.reserve('tests')
        return test(workspace, image_id=image_id) if image_id else test(workspace)
    if hasattr(test, 'set_requirements'):
        run.set_requirements = test.set_requirements
    return run


def repeated(test, workspace, repetitions=3):
    if type(repetitions) is not int or not 2 <= repetitions <= 5:
        raise ValueError('Benchmark repetitions must be 2–5')
    samples = []
    worker = None
    for _ in range(repetitions):
        start = time.monotonic()
        result = test(workspace)
        identity = result.get('worker', 'local:'+platform.node())
        if worker is not None and identity != worker:
            raise ValueError('Benchmark worker changed; samples cannot be compared')
        worker = identity
        samples.append(dict(seconds=time.monotonic()-start, status=result['status']))
    return dict(worker=worker, samples=samples, median_seconds=statistics.median(row['seconds'] for row in samples),
                range_seconds=[min(row['seconds'] for row in samples),max(row['seconds'] for row in samples)],
                note='Repeated isolated test wall time, not model throughput; host load and warm caches may affect results.')


def route(models, history, task_kind, available_memory=None):
    """Only owner-configured models; measured success/latency wins after eligibility."""
    eligible = []
    for index, model in enumerate(models):
        if not isinstance(model, dict) or not isinstance(model.get('name'), str):
            raise ValueError('Routing models need configured names')
        memory = model.get('min_memory_bytes', 0)
        if type(memory) is not int or memory < 0:
            raise ValueError('Model memory requirement must be a nonnegative integer')
        if memory and (available_memory is None or available_memory < memory):
            continue
        if task_kind not in model.get('tasks', ['coding']):
            continue
        rows = [row for row in history if row.get('model') == model['name'] and row.get('task_kind') == task_kind]
        rate = sum(row.get('passed') is True for row in rows)/len(rows) if rows else -1
        latency = statistics.median(row['seconds'] for row in rows) if rows else float('inf')
        eligible.append((rate, -latency, -index, model['name']))
    if not eligible:
        raise ValueError('No configured model meets task/resource requirements')
    return max(eligible)[3]


def approve_maintenance(root, keys, starts, ends):
    """Owner-only exact cache-entry eviction window. No shell/admin actions."""
    import re
    if (not isinstance(keys, list) or not 1 <= len(keys) <= 100 or
            not all(isinstance(key, str) and re.fullmatch('[a-f0-9]{64}', key) for key in keys)):
        raise ValueError('Select 1–100 exact artifact keys')
    if (type(starts) not in (int,float) or type(ends) not in (int,float) or
            not time.time()-60 <= starts < ends <= starts+3600):
        raise ValueError('Maintenance window must be at most one hour and not in the past')
    data = dict(action='evict_artifacts', keys=sorted(set(keys)), starts=starts, ends=ends, used=False)
    identifier = digest(data)
    # Never rearm an identical approval, including after consumption.
    Store(root).compare_and_put('maintenance',identifier,None,data)
    return identifier


def run_maintenance(root, identifier, now=None):
    from autonomy_control import checkpoint
    checkpoint(root)
    store = Store(root)
    now = time.time() if now is None else now
    with store.connect() as db:
        row = db.execute('SELECT data FROM records WHERE category=? AND id=?', ('maintenance', identifier)).fetchone()
        if row is None:
            raise ValueError('Unknown owner approval')
        approval = json.loads(row[0])
        import re
        if not isinstance(approval.get('keys'),list) or not all(
                isinstance(key,str) and re.fullmatch('[a-f0-9]{64}',key) for key in approval['keys']):
            raise ValueError('Invalid maintenance scope')
        if approval['used'] or not approval['starts'] <= now <= approval['ends'] or approval['action'] != 'evict_artifacts':
            raise ValueError('Maintenance approval unavailable or expired')
        approval['used'] = True
        # Consume authority before operation; failures never broaden/replay it.
        store.write(db, 'maintenance', identifier, approval)
    removed = []
    if (Path(root)/'artifact-cache').is_symlink():
        raise ValueError('Cache root cannot be a symlink')
    for key in approval['keys']:
        path = Path(root)/'artifact-cache'/(key+'.json')
        if path.is_file() and not path.is_symlink():
            path.unlink()
            removed.append(key)
    store.put('maintenance-result', identifier, dict(removed=removed, finished=time.time()))
    return removed
