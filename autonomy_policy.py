"""Bounded owner configuration and checks for autonomous development workflows."""
import ast
import difflib
import json
from pathlib import Path
import re
import time

from code_workspace import CodeWorkspace, _parts

TASK_TYPES = ('coding', 'documentation', 'dependency_audit', 'research')
EVIDENCE = ('baseline', 'candidate', 'reproduction', 'heldout', 'review')
EXPECTED = ('passed', 'failed', 'approved')
LIMITS = ('model_stages', 'model_calls', 'test_runs', 'seconds')


def _paths(value, field, maximum=8):
    if not isinstance(value, list) or len(value) > maximum or any(not isinstance(name, str) for name in value):
        raise ValueError(field+' must be a list of up to '+str(maximum)+' relative paths.')
    for name in value:
        _parts(name)
    if len(set(value)) != len(value):
        raise ValueError(field+' must not repeat paths.')
    return value


def task_policy(task):
    kind = task.get('task_type', 'coding')
    if kind not in TASK_TYPES:
        raise ValueError('task_type must be coding, documentation, dependency_audit or research.')
    mode = task.get('test_mode', 'isolated' if kind == 'coding' else 'static')
    if mode not in ('isolated', 'static'):
        raise ValueError('test_mode must be isolated or static.')
    if kind == 'coding' and mode == 'static':
        raise ValueError('Coding tasks require isolated tests; static checks cannot validate code behavior.')
    heldout = _paths(task.get('heldout', []), 'heldout')
    if any(not name.endswith('.py') or not Path(name).name.startswith('test') for name in heldout):
        raise ValueError('Held-out paths must be Python unittest files named test*.py.')
    if set(heldout) & set(task.get('targets', []) + task.get('references', [])):
        raise ValueError('Held-out tests must be separate from targets and model-visible references.')
    if heldout and mode != 'isolated':
        raise ValueError('Held-out tests require isolated mode; static checks cannot run them.')
    if kind == 'documentation' and any(not name.lower().endswith(('.md','.txt','.rst')) for name in task.get('targets',[])):
        raise ValueError('Documentation targets must be Markdown or text.')
    if kind == 'dependency_audit' and any(not (name.endswith('.py') or (Path(name).name.startswith('requirements') and name.endswith('.txt'))) for name in task.get('targets',[])):
        raise ValueError('Dependency audit targets must be Python or requirements text.')
    if kind == 'research':
        if not task.get('references'):
            raise ValueError('Research requires owner-provided local references.')
        if any(not name.lower().endswith(('.md','.txt','.json')) for name in task.get('targets',[])):
            raise ValueError('Research targets must be Markdown, text or JSON.')
    for field, maximum in (('max_diff_lines', 20000), ('failure_cooldown_seconds', 86400)):
        if field in task and (type(task[field]) is not int or not 0 <= task[field] <= maximum):
            raise ValueError(field+' must be an integer from 0 to '+str(maximum)+'.')
    if 'retry_transient' in task and type(task['retry_transient']) is not bool:
        raise ValueError('retry_transient must be boolean.')
    if 'limits' in task:
        limits = task['limits']
        if not isinstance(limits, dict) or set(limits) - set(LIMITS):
            raise ValueError('Task limits support model_stages, model_calls, test_runs and seconds only.')
        for key, value in limits.items():
            if type(value) is not int or not 1 <= value <= (86400 if key == 'seconds' else 1000):
                raise ValueError('Task limit '+key+' is outside its supported range.')
    checks = task.get('acceptance_checks', [])
    if not isinstance(checks, list) or len(checks) > 12:
        raise ValueError('Use at most 12 acceptance_checks.')
    seen = set()
    for row in checks:
        if (not isinstance(row, dict) or set(row) - {'id', 'evidence', 'expected'} or
                not isinstance(row.get('id'), str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,40}', row['id']) or
                row['id'] in seen or row.get('evidence') not in EVIDENCE or row.get('expected') not in EXPECTED):
            raise ValueError('Acceptance checks need unique IDs, known evidence and expected passed/failed/approved.')
        if row['evidence'] == 'review' and row['expected'] != 'approved':
            raise ValueError('Review acceptance checks must expect approved.')
        if row['evidence'] == 'heldout' and not heldout:
            raise ValueError('Held-out acceptance checks require held-out tests.')
        seen.add(row['id'])
    return kind, mode


def plan_policy(plan):
    if not isinstance(plan,dict):raise ValueError('improvement.json must contain an object.')
    for field in ('resume_checkpoints', 'retry_transient'):
        if field in plan and type(plan[field]) is not bool:
            raise ValueError(field+' must be boolean.')
    if 'failure_cooldown_seconds' in plan and (type(plan['failure_cooldown_seconds']) is not int or not 0 <= plan['failure_cooldown_seconds'] <= 86400):
        raise ValueError('failure_cooldown_seconds must be an integer from 0 to 86400.')
    if 'max_diff_lines' in plan and (type(plan['max_diff_lines']) is not int or not 0 <= plan['max_diff_lines'] <= 20000):
        raise ValueError('max_diff_lines must be an integer from 0 to 20000.')
    if 'task_limits' in plan:
        task_policy(dict(targets=[], limits=plan['task_limits']))


def model_task(task):
    """Do not expose held-out names or their contents to the drafting model."""
    result={key: value for key, value in task.items() if key not in ('heldout', 'acceptance_checks', 'limits')}
    heldout=task.get('heldout',[])
    names={name for name in heldout if isinstance(name,str)}|{Path(name).name for name in heldout if isinstance(name,str)} if isinstance(heldout,list) else set()
    for field in ('goal','feedback','acceptance_criteria'):
        if isinstance(result.get(field),str):
            for name in sorted(names,key=len,reverse=True):
                result[field]=result[field].replace(name,'[held-out test]')
    return result


def scope(source, task):
    workspace = CodeWorkspace(str(Path(source).resolve()))
    result = {}
    try:
        for field in ('targets', 'references', 'heldout'):
            rows = []
            for name in task.get(field, []):
                try:
                    text = workspace.read(name)
                    rows.append(dict(path=name, state='present' if text is not None else 'missing',
                                     bytes=len(text.encode('utf8')) if text is not None else 0))
                except (OSError, ValueError) as error:
                    rows.append(dict(path=name, state='unsafe_or_unreadable', error=str(error)[:180]))
            result[field] = rows
    finally:
        workspace.close()
    result['ready'] = not any(row['state'] != 'present' for field in ('references', 'heldout') for row in result[field])
    result['ready'] = result['ready'] and not any(row['state'] == 'unsafe_or_unreadable' for row in result['targets'])
    return result


def diff_stats(before, after):
    changed = []
    additions = deletions = 0
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if not isinstance(old, (str, type(None))) or not isinstance(new, (str, type(None))):
            continue
        lines = list(difflib.unified_diff((old or '').splitlines(), (new or '').splitlines(), lineterm=''))
        plus = sum(line.startswith('+') and not line.startswith('+++') for line in lines)
        minus = sum(line.startswith('-') and not line.startswith('---') for line in lines)
        additions += plus
        deletions += minus
        changed.append(dict(path=name, additions=plus, deletions=minus))
    return dict(files=changed, additions=additions, deletions=deletions, total=additions+deletions)


def _symbols(text):
    if not isinstance(text, str):
        return set()
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return set()
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                if item.name in ('subprocess', 'os', 'shutil', 'socket', 'requests'):
                    aliases[item.asname or item.name] = item.name
        if isinstance(node, ast.ImportFrom) and node.module:
            for item in node.names:
                aliases[item.asname or item.name] = node.module+'.'+item.name
    result = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                name = aliases.get(node.func.id, node.func.id)
            elif isinstance(node.func, ast.Attribute):
                parts = []
                current = node.func
                while isinstance(current, ast.Attribute):
                    parts.insert(0, current.attr)
                    current = current.value
                if isinstance(current, ast.Name):
                    parts.insert(0, aliases.get(current.id, current.id))
                name = '.'.join(parts)
            else:
                continue
            if (name in ('eval', 'exec', 'compile', 'os.system', 'os.popen', 'os.remove', 'os.unlink', 'os.chmod', 'os.chown',
                         'shutil.rmtree', 'socket.connect', 'socket.socket.connect', 'urllib.request.urlopen', 'urllib.request.urlretrieve',
                         'requests.get', 'requests.post', 'requests.request') or
                    name.startswith(('subprocess.', 'http.client.', 'socket.')) and name.rsplit('.', 1)[-1] in
                    ('run', 'Popen', 'call', 'check_call', 'check_output', 'request', 'connect', 'connect_ex')):
                result.add(name)
    return result


def safety(before, after):
    import code_lint
    findings = []
    lint_findings = []
    for name in sorted(set(before) & set(after)):
        if not name.endswith('.py'):
            continue
        for symbol in sorted(_symbols(after[name]) - _symbols(before[name])):
            findings.append(dict(path=name, symbol=symbol))
        introduced = code_lint.introduced(before[name], after[name], name)
        lint_findings.extend(introduced)
        findings.extend(finding for finding in introduced if finding['severity'] == 'error')
    return dict(findings=findings, lint_findings=lint_findings,
                requires_owner_permission=bool(findings),
                note='New risky Python calls and lint errors are flagged; warnings are reported in lint_findings. This static scan is not a security guarantee.')


def acceptance(task, report):
    from autonomy_skills import ordinary_failure, test_signal
    rows = []
    for check in task.get('acceptance_checks', []):
        evidence = check['evidence']
        actual = 'not_verified'
        if evidence in ('baseline', 'candidate'):
            value = report.get(evidence)
            if isinstance(value, dict) and type(value.get('status')) is int:
                kind = test_signal(value)['kind']
                actual = 'passed' if kind == 'passed' else 'failed' if kind in ('assertion_failure', 'test_failure', 'test_error', 'dependency_or_import') else 'not_verified'
        elif evidence == 'reproduction':
            value = report.get('reproduction')
            if isinstance(value, dict) and ordinary_failure(value.get('baseline')) and test_signal(value.get('candidate'))['kind'] == 'passed':
                actual = 'passed'
        elif evidence == 'heldout':
            value = report.get('heldout')
            if isinstance(value, dict):
                actual = 'passed' if value.get('state') == 'passed' else 'failed' if value.get('state') in ('failed', 'flaky', 'unavailable') else 'not_verified'
        elif evidence == 'review':
            value = report.get('review')
            if isinstance(value, dict) and value.get('verdict') == 'approve' and value.get('requires_owner_permission') is False:
                actual = 'approved'
        rows.append(dict(id=check['id'], evidence=evidence, expected=check['expected'], actual=actual,
                         state='met' if actual == check['expected'] else 'unmet' if actual != 'not_verified' else 'not_verified'))
    return rows


def prompt_telemetry(report, stage, original, sent):
    rows = report.setdefault('prompt_telemetry', [])
    row = dict(stage=stage, requested=len(original), sent=len(sent), truncated=len(sent) < len(original))
    rows.append(row)
    report['prompt_telemetry'] = rows[-12:]


def estimate(task, plan):
    kind, mode = task_policy(task)
    enhanced = kind == 'coding' and plan.get('evidence_workflow', False)
    repetitions = plan.get('benchmark_repetitions', 3) if enhanced else 0
    model_calls=(3 if enhanced else 1)+(1 if plan.get('coding_plan',True) else 0)
    return dict(model_stages=(3 if enhanced else 1), model_calls=model_calls, test_runs=(2 + 2*repetitions + 2 if enhanced else 2 if mode == 'isolated' else 0) + (2 if task.get('heldout') else 0),
                note='Minimum planned stages; repairs and retries may add operations. No global budget is reserved by this preview.')


def remaining_estimate(task, plan, completed=()):
    needed=estimate(task,plan)
    completed=set(completed) if isinstance(completed,(list,tuple,set)) else set()
    for key in ('baseline','reproduction-baseline','reproduction-candidate','heldout-baseline','heldout-candidate'):
        if key in completed:needed['test_runs']=max(0,needed['test_runs']-1)
    if any(re.fullmatch(r'candidate-[1-3]',key) for key in completed):needed['test_runs']=max(0,needed['test_runs']-1)
    for key in completed:
        if re.fullmatch(r'(baseline|candidate)-sample-[1-5]',key):needed['test_runs']=max(0,needed['test_runs']-1)
        if key in ('regression-proposal','review'):
            needed['model_calls']=max(0,needed['model_calls']-1)
            needed['model_stages']=max(0,needed['model_stages']-1)
    if 'draft' in completed:
        needed['model_calls']=max(0,needed['model_calls']-(2 if plan.get('coding_plan',True) else 1))
        needed['model_stages']=max(0,needed['model_stages']-1)
    return needed


def budget_preflight(root, task, plan, now=None, completed=()):
    from datetime import datetime, timezone
    from autonomy_store import Store
    needed = remaining_estimate(task,plan,completed)
    from autonomy_runtime import DEFAULT_LIMITS
    configured = plan.get('_policy') or plan.get('budgets') or {}
    limits = dict(DEFAULT_LIMITS, **configured) if isinstance(configured,dict) else DEFAULT_LIMITS
    day = (now or datetime.now(timezone.utc)).date().isoformat()
    used = Store(root, readonly=True).get('budget', day) or {}
    available = {key: max(0, limits[key]-used.get(key, 0)) for key in ('model_calls', 'runtime_seconds') if type(limits.get(key)) is int}
    required = dict(model_calls=needed['model_calls'], runtime_seconds=240*needed['model_calls']+35*needed['test_runs'])
    blocked = any(value < required[key] for key, value in available.items())
    return dict(required=needed, available=available, blocked=blocked)


class TaskBudget:
    def __init__(self, task, plan, counts=None, elapsed=0):
        self.limits = dict(plan.get('task_limits', {}), **task.get('limits', {}))
        self.counts = {key: counts.get(key, 0) if isinstance(counts, dict) and type(counts.get(key)) is int else 0 for key in ('model_stages', 'model_calls', 'test_runs')}
        self.elapsed = elapsed if type(elapsed) in (int,float) and elapsed >= 0 else 0
        self.started = time.monotonic()

    def check(self, kind):
        from autonomy_runtime import BudgetExhausted
        if 'seconds' in self.limits and self.elapsed+time.monotonic()-self.started >= self.limits['seconds']:
            raise BudgetExhausted('Task elapsed-time limit reached; recorded evidence is retained.')
        if kind in self.counts:
            if kind in self.limits and self.counts[kind] >= self.limits[kind]:
                raise BudgetExhausted('Task '+kind.replace('_', ' ')+' limit reached; no additional operation was started.')
            self.counts[kind] += 1

    def public(self):
        return dict(limits=self.limits, counts=self.counts, elapsed_seconds=round(self.elapsed+time.monotonic()-self.started, 3))
