"""Host-aware selection and persistent evidence for development experiments.

No model calls, code execution, downloads, source changes or deployment here.
Scores prioritize experiments; they are not correctness or capability scores.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil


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
        values = {name: workspace.read(name) for name in task['targets']+task.get('references', [])}
    finally:
        workspace.close()
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def read_history(root, limit=100):
    """Read bounded summaries; preserve corrupt originals and skip them."""
    reports = []
    paths = sorted(Path(root).glob('????-??-??-*/report.json'), reverse=True)
    for path in paths[:limit]:
        try:
            if path.stat().st_size > 1024*1024:
                continue
            data = json.loads(path.read_text())
            if isinstance(data, dict) and isinstance(data.get('day'), str):
                for field in ('baseline', 'candidate'):
                    if not isinstance(data.get(field), dict):
                        data[field] = {}
                reports.append(data)
        except (OSError, ValueError):
            continue
    reports.sort(key=lambda row: str(row.get("started", row["day"])), reverse=True)
    return reports


def select_task(source, tasks, history, host):
    """Prioritize new evidence, failures and smaller tasks on a constrained host."""
    ranked = []
    for order, task in enumerate(tasks):
        identifier = task_id(task)
        digest = source_digest(source, task)
        prior = [row for row in history if row.get('task_id') == identifier]
        score = (100 if not prior else 0) + 20*task.get('owner_priority',0)
        reasons = ['not previously evaluated'] if not prior else []
        latest = prior[0] if prior else None
        unchanged = latest is not None and latest.get('source_digest') == digest
        if latest and not unchanged:
            score += 80
            reasons.append('selected source changed since the previous experiment')
        if latest and latest.get('baseline', {}).get('status', 0) != 0:
            score += 50
            reasons.append('previous baseline failed')
        if unchanged:
            score -= 15 * min(len(prior), 6)
            reasons.append('same source previously investigated')
            if latest.get('state') in ('no_change', 'error', 'tests_failed'):
                score -= 40
                reasons.append('avoid repeating an unsuccessful approach without new source evidence')
            if latest.get('state') == 'awaiting_review':
                score -= 100
                reasons.append('an existing candidate already awaits human review')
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
        ranked.append(dict(task_id=identifier, source_digest=digest, score=score,
                           reasons=reasons, goal=task['goal'], order=order,
                           prior_attempts=len(prior), task=task))
    # Oldest previous attempt breaks ties; untried tasks retain configured order.
    ranked.sort(key=lambda item: (-item['score'],
                next((row['day'] for row in history if row.get('task_id') == item['task_id']), ''), item['order']))
    return ranked[0], ranked


def lessons(history, identifier):
    rows = [row for row in history if row.get('task_id') == identifier][:3]
    return [dict(day=row['day'], state=row.get('state'), error=str(row.get('error', ''))[:300],
                 comparison=row.get('comparison'), implementation_plan=row.get('implementation_plan'),
                 approach_digest=row.get('approach_digest'),
                 test_output=str(row.get('candidate', {}).get('output', ''))[-700:]) for row in rows]


def comparison(baseline, candidate, baseline_seconds, candidate_seconds):
    before, after = baseline.get('status'), candidate.get('status')
    if type(before) is not int or type(after) is not int:
        outcome = 'incomplete_test_evidence'
    elif before != 0 and after == 0:
        outcome = 'baseline_failure_resolved_on_selected_tests'
    elif before == 0 and after != 0:
        outcome = 'regression_on_selected_tests'
    elif before == 0 and after == 0:
        outcome = 'both_pass_no_correctness_improvement_established'
    else:
        outcome = 'neither_passes'
    return dict(outcome=outcome, baseline_seconds=baseline_seconds, candidate_seconds=candidate_seconds,
                elapsed_delta_seconds=candidate_seconds-baseline_seconds,
                timing_note='Single noisy wall-clock samples, not a performance benchmark.')
