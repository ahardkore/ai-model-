"""Host-aware selection and persistent evidence for development experiments.

No model calls, code execution, downloads, source changes or deployment here.
Scores prioritize experiments; they are not correctness or capability scores.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3


def memory_capacity(total, available, cgroup=Path('/sys/fs/cgroup')):
    """Combine host memory with finite cgroup v2/v1 limits when exposed."""
    limit = usage = None
    for maximum, current in [('memory.max', 'memory.current'),
                             ('memory/memory.limit_in_bytes', 'memory/memory.usage_in_bytes')]:
        try:
            raw = (cgroup/maximum).read_text().strip()
            if raw == 'max':
                continue
            candidate = int(raw)
            used = int((cgroup/current).read_text().strip())
            if candidate > 0 and used >= 0:
                limit, usage = candidate, used
                break
        except (OSError, ValueError):
            continue
    if limit is not None:
        total = min(total, limit) if total is not None else limit
        headroom = max(0, limit-usage)
        available = min(available, headroom) if available is not None else headroom
    return dict(memory_total_bytes=total, memory_available_bytes=available,
                cgroup_memory_limit_bytes=limit, cgroup_memory_usage_bytes=usage)


_thermal_cache = {}


def _cpu_celsius():
    """SoC temperature from thermal_zone0, or None off-Pi/unavailable."""
    try:
        return round(int(Path('/sys/class/thermal/thermal_zone0/temp').read_text().strip()) / 1000, 1)
    except (OSError, ValueError):
        return None


def _throttle_flags():
    """Parsed `vcgencmd get_throttled`, or None when unavailable (non-Pi)."""
    import subprocess
    binary = shutil.which('vcgencmd')
    if not binary:
        return None
    try:
        out = subprocess.run([binary, 'get_throttled'], capture_output=True, text=True, timeout=3).stdout
        value = int(out.strip().split('=', 1)[1], 16)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None
    return dict(raw=value, undervolt_now=bool(value & 0x1), capped_now=bool(value & 0x2),
                throttled_now=bool(value & 0x4))


def thermal_state():
    """Cached (30 s) temperature/throttle snapshot; never raises."""
    import time
    now = time.monotonic()
    cached = _thermal_cache.get('value')
    if cached is not None and now - _thermal_cache.get('at', 0) < 30:
        return cached
    value = dict(celsius=_cpu_celsius(), throttled=_throttle_flags())
    _thermal_cache.update(at=now, value=value)
    return value


def host_profile(root):
    from cpu_policy import available_cpus
    memory = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            key, value = line.split(':', 1)
            if key in ('MemAvailable', 'MemTotal'):
                memory[key] = int(value.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    try:
        load = list(os.getloadavg())
    except OSError:
        load = None
    disk = shutil.disk_usage(root)
    capacity = memory_capacity(memory.get('MemTotal'), memory.get('MemAvailable'))
    return dict(cpus=available_cpus(), **capacity, load_average=load,
                disk_free_bytes=disk.free, disk_total_bytes=disk.total,
                docker_installed=shutil.which('docker') is not None,
                thermal=thermal_state(),
                note='Snapshot only; visible cgroup limits are included when readable; memory/load can change during inference.')


def task_id(task):
    identity = ({'owner_goal': task['owner_goal'], 'targets': task['targets'],
                 'references': task.get('references', [])} if task.get('owner_goal') else task)
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:20]


def source_digest(source, task):
    # Use the same no-symlink reads as code drafting, not arbitrary filesystem reads.
    from code_workspace import CodeWorkspace
    workspace = CodeWorkspace(str(Path(source).resolve()))
    try:
        values = {name: workspace.read(name) for name in task['targets']+task.get('references', [])+task.get('heldout', [])}
    finally:
        workspace.close()
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def read_history(root, limit=100):
    """Read bounded summaries; preserve corrupt originals and skip them."""
    root = Path(root)
    reports = []
    reviews = {}
    try:
        from autonomy_store import Store
        reviews = {row.get('id'):row.get('decision') for row in Store(root, readonly=True).rows('owner-review', 100)
                   if row.get('decision') in ('accepted', 'rejected')}
    except (OSError, ValueError, sqlite3.DatabaseError):
        pass  # Missing/unreadable reviews never clear pending owner work.
    paths = sorted(root.glob('????-??-??-*/report.json'), reverse=True)
    for path in paths[:limit]:
        try:
            if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 1024*1024:
                continue
            with path.open('rb') as stream:
                data = json.loads(stream.read(1024*1024+1))
            if isinstance(data, dict) and isinstance(data.get('day'), str):
                from progress_summary import normalize_yield
                data = normalize_yield(data)
                for field in ('baseline', 'candidate'):
                    if not isinstance(data.get(field), dict):
                        data[field] = {}
                identifier = data.get('experiment_id')
                if not isinstance(identifier, str) or not identifier:
                    identifier = path.parent.name
                    data['experiment_id'] = identifier
                if identifier in reviews:
                    data['owner_review'] = reviews[identifier]
                reports.append(data)
        except (OSError, ValueError):
            continue
    reports.sort(key=lambda row: str(row.get("started", row["day"])), reverse=True)
    return reports


PENDING_REVIEW = frozenset(('awaiting_review', 'needs_permission', 'review_changes_requested'))
FAILURES = frozenset(('error','tests_failed','no_reproduction','flaky_tests','heldout_failed','acceptance_failed','reference_conflict','runner_error','no_tests','incomplete_evidence'))


def failure_cooldown(task, latest, seconds, now=None):
    from datetime import datetime, timezone
    if not isinstance(latest,dict) or latest.get('state') not in FAILURES:
        return None
    value=task.get('failure_cooldown_seconds',seconds)
    if type(value) is not int or value<=0:
        return None
    try:
        when=datetime.fromisoformat(latest.get('finished') or latest.get('started') or latest['day'])
        if when.tzinfo is None:when=when.replace(tzinfo=timezone.utc)
        current=now or datetime.now(timezone.utc)
        if current.tzinfo is None:current=current.replace(tzinfo=timezone.utc)
        retry=when.timestamp()+value
        return retry if current.timestamp()<retry else None
    except (KeyError,ValueError,TypeError):
        return None


def select_task(source, tasks, history, host, *, exclude_pending=False, model_for_task=None, cooldown=0, now=None):
    """Prioritize new evidence, failures and smaller tasks on a constrained host."""
    ranked = []
    history = sorted((row for row in history if isinstance(row, dict)),
                     key=lambda row: str(row.get('started') or row.get('day') or ''), reverse=True)
    for order, task in enumerate(tasks):
        identifier = task_id(task)
        digest = source_digest(source, task)
        prior = [row for row in history if row.get('task_id') == identifier]
        score = (100 if not prior else 0) + 20*task.get('owner_priority',0)
        reasons = ['not previously evaluated'] if not prior else []
        latest = prior[0] if prior else None
        unchanged = latest is not None and latest.get('source_digest') == digest
        blocked = None
        model_error = None
        selected_model = None
        if latest and not unchanged:
            score += 80
            reasons.append('selected source changed since the previous experiment')
        baseline = latest.get('baseline') if latest else None
        if isinstance(baseline, dict) and type(baseline.get('status')) is int and baseline['status'] != 0:
            from autonomy_skills import test_signal
            if test_signal(baseline)['repairable']:
                score += 50
                reasons.append('previous baseline failed')
        if unchanged:
            score -= 15 * min(len(prior), 6)
            reasons.append('same source previously investigated')
            if latest.get('state') in ('no_change', 'error', 'tests_failed', 'no_reproduction'):
                score -= 40
                reasons.append('avoid repeating an unsuccessful approach without new source evidence')
        # A later failed/manual attempt must not erase an earlier owner decision
        # or an unresolved candidate for the same source. Reverting source to a
        # previous digest also restores that candidate's hold.
        pending = [row for row in prior if row.get('source_digest') == digest and row.get('state') in PENDING_REVIEW]
        unresolved = [row for row in pending if row.get('owner_review') not in ('accepted', 'rejected')]
        accepted = [row for row in pending if row.get('owner_review') == 'accepted']
        if unresolved or accepted:
            score -= 100
            blocked = 'pending_review'
            reasons.append('an existing candidate needs owner review' if unresolved else
                           'owner accepted the unchanged candidate; no automatic rerun')
        elif pending:
            reasons.append('owner rejected the previous candidate; an explicit retry is eligible')
        retry_after=failure_cooldown(task,latest,cooldown,now) if unchanged else None
        if retry_after and not blocked:
            blocked='cooldown'
            reasons.append('owner-configured failure cooldown is active for unchanged source')
        if model_for_task is not None:
            try:
                selected_model = model_for_task(task)
                if not selected_model:
                    raise ValueError('No configured model is available for this task')
            except ValueError as error:
                if not blocked:
                    blocked = 'needs_model_setup'
                model_error = str(error)[:300]
                reasons.append(model_error)
        feedback = task.get('feedback', '')
        if any(row.get('regression_task') and row.get('task_id')==identifier for row in history):
            score+=35
            reasons.append('deduplicated regression evidence exists for this scoped task')
        if feedback:
            score += 30
            reasons.append('explicit owner feedback supplied')
        # Relative ranking, not a new admission/approval mechanism.
        cost = len(task['targets']) + len(task.get('references', []))
        available = host.get('memory_available_bytes')
        if available is not None and available < 2*1024**3:
            score -= cost * 3
            reasons.append('prefer smaller file sets on this memory-constrained host')
        item = dict(task_id=identifier, source_digest=digest, score=score,
                    reasons=reasons, goal=task['goal'], task_kind=task.get('task_kind',task.get('task_type','coding')), order=order,
                    prior_attempts=len(prior), task=task)
        if isinstance(selected_model,str):
            item['model'] = selected_model
        if blocked:
            item['blocked'] = blocked
        if model_error:
            item['model_error'] = model_error
        if retry_after:
            item['retry_after']=retry_after
        ranked.append(item)
    # Oldest previous attempt breaks ties; untried tasks retain configured order.
    ranked.sort(key=lambda item: (-item['score'],
                next((str(row.get('day') or '') for row in history if row.get('task_id') == item['task_id']), ''), item['order']))
    eligible = [item for item in ranked if not item.get('model_error') and item.get('blocked')!='cooldown' and
                (not exclude_pending or item.get('blocked') != 'pending_review')]
    return (eligible[0] if eligible else None), ranked


def lessons(history, identifier):
    from autonomy_skills import decision as evidence_decision, prompt_attempts, public_decision, short_signal
    rows = sorted((row for row in history if isinstance(row,dict) and row.get('task_id') == identifier),
                  key=lambda row: str(row.get('started') or row.get('day') or ''), reverse=True)[:3]
    result = []
    for row in rows:
        item = dict(day=str(row.get('day',''))[:10], state=str(row.get('state',''))[:60], error=str(row.get('error', ''))[:240])
        comparison = row.get('comparison')
        if isinstance(comparison,dict) and isinstance(comparison.get('outcome'),str):
            item['comparison'] = dict(outcome=comparison['outcome'][:100])
        plan = row.get('implementation_plan')
        if isinstance(plan,dict):
            item['implementation_plan'] = {key:[value[:140] for value in plan[key][:1] if isinstance(value,str)]
                                          for key in ('changes','verification','limitations','assumptions','alternatives','decision_criteria','risks') if isinstance(plan.get(key),list)}
        if isinstance(row.get('approach_digest'),str):
            item['approach_digest'] = row['approach_digest'][:64]
        candidate = row.get('candidate')
        if isinstance(candidate,dict) and isinstance(candidate.get('output'),str):
            item['test_output'] = candidate['output'][-300:]
        decision = public_decision(row.get('decision'))
        if not decision and isinstance(row.get('baseline'),dict) and type(row['baseline'].get('status')) is int:
            if isinstance(candidate,dict) and type(candidate.get('status')) is int:
                decision=public_decision(evidence_decision(row['baseline'],candidate))
            else:
                decision=public_decision(evidence_decision(row['baseline']))
        if decision:
            item['decision'] = {key:decision[key] for key in ('action','reason') if key in decision}
            for key in ('baseline','candidate'):
                signal=short_signal(decision.get(key))
                if signal:
                    item['decision'][key] = signal
        attempts = prompt_attempts(row.get('attempts'))
        if attempts:
            item['attempts'] = attempts[-2:]
        if row.get('stop_reason') in ('owner_paused','owner_control_unavailable','waiting_for_idle','disabled','activity_unavailable','idle_conditions'):
            item['stop_reason'] = row['stop_reason']
        if row.get('state') == 'yielded' and isinstance(row.get('message'), str):
            item['message'] = row['message'][:240]
        result.append(item)
    return result


def comparison(baseline, candidate, baseline_seconds, candidate_seconds):
    from autonomy_skills import UNUSABLE, test_signal
    before, after = test_signal(baseline), test_signal(candidate)
    if before['kind'] in UNUSABLE or after['kind'] in UNUSABLE:
        outcome = 'incomplete_test_evidence'
        if before['kind'] == 'no_tests' or after['kind'] == 'no_tests':
            outcome = 'no_tests_discovered'
        elif before['kind'] in ('runner_timeout','runner_error') or after['kind'] in ('runner_timeout','runner_error'):
            outcome = 'runner_evidence_unavailable'
    elif before['kind'] != 'passed' and after['kind'] == 'passed':
        outcome = 'baseline_failure_resolved_on_selected_tests'
    elif before['kind'] == 'passed' and after['kind'] != 'passed':
        outcome = 'regression_on_selected_tests'
    elif before['kind'] == after['kind'] == 'passed':
        outcome = 'both_pass_no_correctness_improvement_established'
    else:
        outcome = 'neither_passes'
    return dict(outcome=outcome, baseline_seconds=baseline_seconds, candidate_seconds=candidate_seconds,
                elapsed_delta_seconds=candidate_seconds-baseline_seconds,
                timing_note='Single noisy wall-clock samples, not a performance benchmark.')
