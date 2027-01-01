"""Resource accounting, repeat measurements, routing and scoped maintenance."""
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import statistics
import time

from autonomy_store import Store, digest


DEFAULT_LIMITS = dict(runtime_seconds=3600, model_calls=24, storage_bytes=268435456, workers=1)


class BudgetExhausted(ValueError):
    pass


class ModelSetupError(ValueError):
    pass


class RunnerSetupError(ValueError):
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
        import stat
        size = 0
        count = 0
        def failed(error):
            if not isinstance(error, FileNotFoundError):
                raise error
        for directory, folders, files in os.walk(self.root, followlinks=False, onerror=failed):
            folders[:] = [name for name in folders if not (Path(directory)/name).is_symlink()]
            for name in files:
                count += 1
                if count > 20000:
                    raise BudgetExhausted('Autonomy storage scan limit reached; owner retention required')
                path = Path(directory)/name
                try:
                    info = path.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # Concurrent log rotation or exact owner-approved eviction.
                if stat.S_ISREG(info.st_mode):
                    size += info.st_size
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
    if hasattr(type(test), 'restore_environment') or 'restore_environment' in getattr(test,'__dict__',{}):
        run.restore_environment = test.restore_environment
    run.image_id = image_id
    return run


def repeated(test, workspace, repetitions=3, *, checkpoint=None, stage_prefix=None):
    from autonomy_skills import UNUSABLE, public_signal, test_result, test_signal
    if type(repetitions) is not int or not 2 <= repetitions <= 5:
        raise ValueError('Benchmark repetitions must be 2–5')
    samples = []
    worker = None
    for index in range(repetitions):
        start = time.monotonic()
        operation = lambda: test_result(test(workspace))
        result = checkpoint.run(stage_prefix+'-'+str(index+1), operation) if checkpoint and stage_prefix else operation()
        identity = result.get('worker', 'local:'+platform.node())
        if worker is not None and identity != worker:
            raise ValueError('Benchmark worker changed; samples cannot be compared')
        worker = identity
        signal=test_signal(result)
        duration=time.monotonic()-start
        if checkpoint and stage_prefix:
            duration=checkpoint.data['stages'][stage_prefix+'-'+str(index+1)].get('duration_seconds',duration)
        sample=dict(seconds=duration, status=result['status'])
        if signal['kind'] != 'passed':
            sample['signal']=public_signal(signal)
        samples.append(sample)
        if signal['kind'] in UNUSABLE:
            break  # Do not consume more samples on a known infrastructure failure.
    return dict(worker=worker, samples=samples, median_seconds=statistics.median(row['seconds'] for row in samples),
                range_seconds=[min(row['seconds'] for row in samples),max(row['seconds'] for row in samples)],
                note='Repeated isolated test wall time, not model throughput; host load and warm caches may affect results.')


def coding_model(name, configured):
    if not isinstance(configured, dict) or not isinstance(name, str):
        return False
    location = configured.get(name)
    return (isinstance(location, str) and bool(location.strip())
            and ((location.startswith('ollama:') and bool(location[7:].strip()))
                 or (location.startswith('cluster:') and bool(location[8:].strip()))
                 or location.startswith('lamq:') or location.endswith('.gguf')))


def model_settings(source, data_root):
    """Read owner configuration and explicitly installed managed names; no network."""
    path = Path(source)/'settings.json'
    try:
        with path.open('rb') as stream:
            raw = stream.read(1024*1024+1)
        if len(raw) > 1024*1024:
            raise ValueError('settings.json is too large')
        settings = json.loads(raw)
    except (OSError, ValueError) as error:
        raise ModelSetupError('settings.json is unavailable or invalid; configure an installed coding model.') from error
    if not isinstance(settings, dict) or not isinstance(settings.get('models'), dict):
        raise ModelSetupError('settings.json must contain a models object.')
    from chat_model_setup import register
    register(settings, data_root)
    return settings


def model_limits(name, location, available_memory=None, context=8192, minimum=0):
    """Explain a known model limit; custom/cluster models retain owner control."""
    from chat_model_setup import model_profile
    if type(minimum) is not int or not 0 <= minimum <= 2**50:
        return name+' memory minimum must be a nonnegative integer up to 2^50.'
    profile = model_profile(location)
    if profile and not profile['autonomy_coding']:
        return (name+' is not suitable for autonomous structured coding (limited model). '
                'Configure a coding-capable model; Grove does not download one automatically.')
    if profile:
        if type(context) is int:
            requested = context
        elif isinstance(context, str) and context.isascii() and context.isdigit():
            try:
                requested = int(context)
            except ValueError:
                requested = 0
        else:
            requested = 0
        if requested <= 0:
            return name+' cannot use the configured ollama_context; set it to a positive integer.'
        if requested > profile['context_tokens']:
            return (name+' has a published context limit of '+str(profile['context_tokens'])+
                    ' tokens; settings.json requests '+str(requested)+'. Lower ollama_context or choose a different model.')
    required = minimum or (profile['min_memory_bytes'] if profile else 0)
    if not required:
        return None
    def label(amount):
        if amount % 1024**3 == 0:
            return str(amount//1024**3)+' GiB'
        if amount % 1024**2 == 0:
            return str(amount//1024**2)+' MiB'
        return str(amount)+' bytes'
    if type(available_memory) not in (int, float) or (type(available_memory) is float and not math.isfinite(available_memory)) or available_memory < 0:
        return name+' needs at least '+label(required)+' available RAM; Grove could not measure it. Check host memory; this minimum cannot be verified without a measurement.'
    if available_memory < required:
        return (name+' needs at least '+label(required)+' available RAM; Grove measured '+label(int(available_memory))+
                '. Choose a smaller eligible model or free memory; an explicit minimum can override the catalog floor for known GPU/offload capacity.')
    return None


def _installed_coding_fallback(configured, available_memory=None, context=8192):
    """Smallest installed autonomy-capable model, for plans naming none.

    Only models Grove knows (chat_model_setup profiles) flagged
    autonomy_coding qualify, and each must pass the same model_limits
    checks (context, measured free RAM) an explicitly named plan model
    faces. Smallest sufficient floor wins, so the tight pi5-4gb tier
    resolves to a model that fits its budget. Custom/unknown models
    still require explicit naming in improvement.json; cluster plans
    never reach this fallback.
    """
    from chat_model_setup import model_profile
    if not isinstance(configured, dict):
        return None
    candidates = []
    for name, location in configured.items():
        if not isinstance(name, str) or not coding_model(name, configured):
            continue
        profile = model_profile(location)
        if not profile or not profile['autonomy_coding']:
            continue
        if model_limits(name, location, available_memory, context, 0):
            continue
        candidates.append((profile['min_memory_bytes'], name))
    return min(candidates)[1] if candidates else None


def model_for_task(plan, task, configured, history=(), available_memory=None, context=8192):
    """Resolve routing/fixed/cluster models for the selected task.

    When the plan names no model at all, fall back to the smallest
    installed autonomy-capable model (see _installed_coding_fallback);
    an explicit plan model is still honoured exactly and never
    overridden by the fallback.
    """
    cluster = plan.get('cluster') or {}
    if not isinstance(cluster, dict):
        raise ModelSetupError('cluster must be an object with an explicit inventory')
    if cluster.get('model') is not None:
        if not isinstance(cluster['model'], str) or not cluster['model'].strip():
            raise ModelSetupError('cluster model must be an installed worker model tag')
        return 'Cluster coding'  # Explicit remote; never silently fall back to local.
    kind = task.get('task_kind', task.get('task_type', 'coding'))
    routing = plan.get('routing_models')
    if routing and (not isinstance(routing,(list,tuple)) or any(not isinstance(item,dict) or kind in item.get('tasks',['coding']) for item in routing)):
        try:
            return route(routing, history, kind, available_memory, configured=configured, context=context)
        except ValueError as error:
            if not str(error).startswith('No configured model meets'):
                raise ModelSetupError(str(error)[:300]) from None
            message = 'No explicitly configured routing model meets task kind '+str(kind)[:60]+' and its memory/capability requirements.'
            detail = str(error).partition('. ')[2]
            if detail:
                message += ' '+detail
            raise ModelSetupError(message[:600]) from None
    fixed = plan.get('model')
    if not fixed:
        fixed = _installed_coding_fallback(configured, available_memory, context)
        if not fixed:
            raise ModelSetupError('Configure a coding model for this task in improvement.json (model or routing_models), or install an autonomy-capable coding model and name it in settings.json.')
    if not coding_model(fixed, configured):
        raise ModelSetupError('Set improvement.json model to an installed coding-capable model name in settings.json.')
    issue = model_limits(fixed, configured.get(fixed), available_memory, context, plan.get('model_min_memory_bytes',0))
    if issue:
        raise ModelSetupError(issue)
    return fixed


def route(models, history, task_kind, available_memory=None, configured=None, context=8192):
    """Owner-scoped routing: smoothed success, then median elapsed time and order."""
    if not isinstance(models, (list, tuple)):
        raise ValueError('Routing models must be an explicit list')
    eligible, rejections = [], []
    seen = set()
    history = history if isinstance(history, (list, tuple)) else ()
    for index, model in enumerate(models):
        if not isinstance(model, dict) or not isinstance(model.get('name'), str) or not model['name'].strip():
            raise ValueError('Routing models need configured names')
        name = model['name']
        if name in seen:
            raise ValueError('Routing model names must be distinct')
        seen.add(name)
        memory = model.get('min_memory_bytes', 0)
        if type(memory) is not int or not 0 <= memory <= 2**50:
            raise ValueError('Model memory requirement must be a nonnegative integer up to 2^50')
        tasks = model.get('tasks', ['coding'])
        if not isinstance(tasks, (list, tuple)) or not all(isinstance(kind, str) for kind in tasks):
            raise ValueError('Routing tasks must be a list of labels')
        if task_kind not in tasks:
            continue
        if configured is not None and not coding_model(name, configured):
            rejections.append(name+' is not configured as an installed coding model')
            continue
        issue = model_limits(name, configured.get(name) if configured is not None else None, available_memory, context, memory)
        if issue:
            rejections.append(issue)
            continue
        rows = [row for row in history if isinstance(row, dict) and row.get('model') == name and row.get('task_kind') == task_kind
                and type(row.get('passed')) is bool and type(row.get('seconds')) in (int, float)
                and math.isfinite(row['seconds']) and row['seconds'] >= 0]
        # An untried model starts at 0.5: it can be tried after failures, while
        # repeated successes outrank a single lucky sample. Never infer quality.
        successes = sum(row['passed'] for row in rows)
        score = (successes+1)/(len(rows)+2)
        latency = statistics.median(row['seconds'] for row in rows) if rows else float('inf')
        eligible.append((score, -latency, -index, name))
    if not eligible:
        message = 'No configured model meets task/resource requirements'
        if rejections:
            message += '. '+'; '.join(rejections[:3])
            if len(rejections)>3:
                message += '; additional routes are also unavailable'
        raise ValueError(message[:600])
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
