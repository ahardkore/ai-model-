"""Bounded evidence interpretation and owner-only diagnostics for autonomy."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from code_workspace import CodeWorkspace

INFRASTRUCTURE = frozenset(('runner_error','runner_timeout','no_tests','incomplete_evidence','configuration_error','needs_runner_setup'))


def test_counts(output, retry_count=None):
    if not isinstance(output, str):
        return dict(retry_count=retry_count) if type(retry_count) is int and retry_count>0 else {}
    text = output[-16000:]
    match = re.search(r'\bRan\s+(\d+)\s+tests?\b', text, re.I)
    if not match:
        return dict(retry_count=retry_count) if type(retry_count) is int and retry_count>0 else {}
    result = dict(discovered=int(match.group(1)))
    if type(retry_count) is int and retry_count>0:result['retry_count']=retry_count
    for label in ('failures', 'errors', 'skipped'):
        item = re.search(r'\b'+label+r'=(\d+)', text, re.I)
        if item:
            result[label] = int(item.group(1))
    return result


def failure_signature(kind, evidence):
    normalized = []
    for line in evidence:
        line = re.sub(r'/[^\s"\']+/(?:[^/\s"\']+)', lambda match: match.group(0).rsplit('/', 1)[-1], str(line))
        line = re.sub(r'\bline\s+\d+\b', 'line #', line, flags=re.I)
        line = re.sub(r'\b0x[0-9a-f]+\b', '0x#', line, flags=re.I)
        line = re.sub(r'\b\d{4}-\d{2}-\d{2}[T ][0-9:.+Z-]+', '<timestamp>', line)
        normalized.append(line.strip())
    return hashlib.sha256((kind+'\n'+'\n'.join(normalized[:2])).encode('utf8')).hexdigest()[:20]


def flakiness(samples):
    from autonomy_skills import ORDINARY, UNUSABLE, test_signal
    rows = [row for row in samples if isinstance(row, dict)] if isinstance(samples, (list, tuple)) else []
    kinds = []
    for row in rows:
        result=row.get('result',row)
        signal=row.get('signal') if isinstance(row.get('signal'),dict) else result.get('signal') if isinstance(result,dict) else None
        kinds.append(signal['kind'] if isinstance(signal,dict) and signal.get('kind') in ORDINARY|UNUSABLE|{'passed','test_error','dependency_or_import'} else test_signal(result)['kind'])
    valid = [kind for kind in kinds if kind == 'passed' or kind in ORDINARY]
    passed = valid.count('passed')
    failed = len(valid)-passed
    if any(kind in UNUSABLE for kind in kinds):
        state = 'unavailable'
    elif any(kind in ('test_error','dependency_or_import') for kind in kinds):
        state = 'mixed_nonordinary' if passed else 'nonordinary_failure'
    elif passed and failed:
        state = 'flaky'
    elif not valid:
        state = 'insufficient'
    elif len(valid) < 2:
        state = 'insufficient'
    elif failed:
        state = 'stable_failure'
    else:
        state = 'stable_pass'
    return dict(state=state, samples=len(rows), passed=passed, failed=failed,
                note='Mixed ordinary results are flaky; infrastructure faults are separate and are not model failures.')


def retry_runner(test, workspace, enabled=True, sleep=None, before=None):
    """Retry only a runner's explicit transient completion, never an unknown receipt."""
    from autonomy_skills import test_result, test_signal
    sleep=sleep or time.sleep
    attempts = 3 if enabled else 1
    for index in range(attempts):
        if before:before()
        value = test_result(test(workspace))
        if (index+1 >= attempts or value.get('retryable') is not True or type(value.get('status')) is not int or
                value['status'] == 0 or test_signal(value)['kind'] not in ('runner_timeout','runner_error') or
                value.get('state') in ('unknown','submitting','queued','running')):
            if index:
                value['retry_count'] = index
            return value
        sleep(0.25*(2**index))
    return value


def heldout(folder, phase, targets, references, tests, test):
    folder = Path(folder)/('heldout-'+phase)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, text in {**targets, **references, **tests}.items():
        if text is None:
            continue
        path = folder/name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_text(text, encoding='utf8')
        path.chmod(0o600)
    workspace = CodeWorkspace(str(folder))
    try:
        return test(workspace)
    finally:
        workspace.close()


def environment_identity(result):
    if not isinstance(result, dict):
        return {}
    environment = result.get('environment')
    identity = {}
    if isinstance(environment, dict):
        for key in ('identity','image_id'):
            if isinstance(environment.get(key), str) and environment[key]:
                identity[key] = environment[key][:300]
    if isinstance(result.get('worker'), str) and result['worker']:
        identity['worker'] = result['worker'][:200]
    return identity


def heldout_status(baseline, candidate):
    from autonomy_skills import UNUSABLE, test_signal
    before, after = test_signal(baseline), test_signal(candidate)
    if before['kind'] in UNUSABLE or after['kind'] in UNUSABLE:
        state = 'unavailable'
    elif after['kind'] == 'passed':
        state = 'passed'
    else:
        state = 'failed'
    return dict(state=state, baseline=before['kind'], candidate=after['kind'],
                note='Held-out content is never passed to the drafting or review model. Passing held-out tests is not application-wide proof.')


def public_fields(report):
    if not isinstance(report,dict):return {}
    def text(value,limit=240):return value[:limit] if isinstance(value,str) else None
    def strings(value,limit=8,width=240):return [text(item,width) for item in value[:limit] if isinstance(item,str)] if isinstance(value,list) else []
    def ints(value,keys):return {key:value[key] for key in keys if type(value.get(key)) is int and 0<=value[key]<=10**12} if isinstance(value,dict) else {}
    def rows(value,limit=12):return [item for item in value[:limit] if isinstance(item,dict)] if isinstance(value,list) else []
    result={}
    for field in ('task_type','test_mode'):
        value=text(report.get(field),40)
        if value:result[field]=value
    value=report.get('checkpoint')
    if isinstance(value,dict):
        clean={key:value[key] for key in ('schema','resumable') if type(value.get(key)) is (int if key=='schema' else bool)}
        clean.update(completed=strings(value.get('completed'),40,80),reused=strings(value.get('reused'),30,80))
        inflight=value.get('inflight')
        if isinstance(inflight,dict):clean['inflight']={key:text(inflight.get(key),80) for key in ('stage','started','kind') if text(inflight.get(key),80)}
        result['checkpoint']=clean
    value=report.get('heldout')
    if isinstance(value,dict):
        clean={key:text(value.get(key),240) for key in ('state','baseline','candidate','note') if text(value.get(key),240)}
        clean['paths']=strings(value.get('paths'),8,512);result['heldout']=clean
    value=report.get('flakiness')
    if isinstance(value,dict):
        clean={}
        for phase in ('baseline','candidate'):
            item=value.get(phase)
            if isinstance(item,dict):
                clean[phase]=dict(ints(item,('samples','passed','failed')),state=text(item.get('state'),40))
        if clean:result['flakiness']=clean
    value=report.get('task_budget')
    if isinstance(value,dict):
        clean={key:ints(value.get(key),('model_stages','model_calls','test_runs','seconds')) for key in ('limits','counts')}
        elapsed=value.get('elapsed_seconds')
        if type(elapsed) in (int,float) and 0<=elapsed<=10**12:clean['elapsed_seconds']=elapsed
        result['task_budget']=clean
    value=report.get('diff_stats')
    if isinstance(value,dict):
        clean=ints(value,('additions','deletions','total'))
        clean['files']=[dict(path=text(item.get('path'),512),**ints(item,('additions','deletions'))) for item in rows(value.get('files'),8) if text(item.get('path'),512)]
        result['diff_stats']=clean
    value=report.get('safety')
    if isinstance(value,dict):
        clean={'findings':[dict(path=text(item.get('path'),512),symbol=text(item.get('symbol'),160)) for item in rows(value.get('findings'),12) if text(item.get('path'),512) and text(item.get('symbol'),160)]}
        if type(value.get('requires_owner_permission')) is bool:clean['requires_owner_permission']=value['requires_owner_permission']
        if text(value.get('note'),240):clean['note']=text(value['note'],240)
        result['safety']=clean
    value=report.get('acceptance_checks')
    if isinstance(value,list):
        result['acceptance_checks']=[{key:text(item.get(key),60) for key in ('id','evidence','expected','actual','state') if text(item.get(key),60)} for item in rows(value)]
    value=report.get('prompt_telemetry')
    if isinstance(value,list):
        clean=[]
        for item in rows(value):
            row=ints(item,('requested','sent'))
            if text(item.get('stage'),80):row['stage']=text(item['stage'],80)
            if type(item.get('truncated')) is bool:row['truncated']=item['truncated']
            clean.append(row)
        result['prompt_telemetry']=clean
    value=report.get('test_counts')
    if isinstance(value,dict):
        result['test_counts']={key:ints(value.get(key),('discovered','failures','errors','skipped','retry_count')) for key in ('baseline','candidate','heldout_baseline','heldout_candidate') if isinstance(value.get(key),dict)}
    value=report.get('budget_preflight')
    if isinstance(value,dict):
        clean={key:ints(value.get(key),('model_stages','test_runs','model_calls','runtime_seconds')) for key in ('required','available') if isinstance(value.get(key),dict)}
        if type(value.get('blocked')) is bool:clean['blocked']=value['blocked']
        result['budget_preflight']=clean
    value=report.get('reference_integrity')
    if isinstance(value,dict):
        clean={'paths':strings(value.get('paths'),8,512),'changed':strings(value.get('changed'),8,512)}
        if type(value.get('checked')) is bool:clean['checked']=value['checked']
        result['reference_integrity']=clean
    value=report.get('test_environment')
    if isinstance(value,dict):result['test_environment']={key:text(value.get(key),300) for key in ('worker','identity','image_id') if text(value.get(key),300)}
    for field in ('workflow_checks','baseline_workflow_checks'):
        value=report.get(field)
        if not isinstance(value,dict):continue
        clean={'workflow':text(value.get('workflow'),40),'issues':strings(value.get('issues'),12,300),'checks':[],'changes':[]}
        for item in rows(value.get('changes'),8):
            row={key:text(item.get(key),512) for key in ('path','kind') if text(item.get(key),512)}
            for key in ('added','removed'):
                if key in item:row[key]=strings(item[key],50,240)
            clean['changes'].append(row)
        for item in rows(value.get('checks'),8):
            row={key:text(item.get(key),512) for key in ('path',) if text(item.get(key),512)}
            row.update(ints(item,('local_links',)))
            for key in ('imports','declared','local_citations','quoted_references'):
                if key in item:row[key]=strings(item[key],20,240)
            clean['checks'].append(row)
        result[field]=clean
    return result


def evidence_summary(root, identifier):
    from autonomy_checkpoint import ID
    if not isinstance(identifier, str) or not ID.fullmatch(identifier):
        raise ValueError('Use an exact experiment ID.')
    root = Path(root)
    folder = root/identifier
    if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root.resolve():
        raise ValueError('Experiment folder not found or unsafe.')
    path = folder/'report.json'
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024*1024:
        raise ValueError('Experiment report is missing, unsafe or oversized.')
    report = json.loads(path.read_text(encoding='utf8'))
    if not isinstance(report, dict):
        raise ValueError('Invalid experiment report.')
    result = {key: report[key] for key in ('experiment_id','day','state','goal','task_kind','changed','comparison','deployment','source_changed_during_run') if key in report}
    result.update(public_fields(report))
    from autonomy_skills import public_decision
    decision = public_decision(report.get('decision'))
    if decision:
        result['decision'] = decision
    return result


def retention_preview(root, older_than_days=30, limit=100):
    if type(older_than_days) is not int or not 0 <= older_than_days <= 3650 or type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Use 0–3650 days and a limit from 1 to 1000.')
    root = Path(root)
    latest = None
    try:
        latest = json.loads((root/'latest.json').read_text(encoding='utf8')).get('experiment_id')
    except (OSError, ValueError, AttributeError):
        pass
    now = time.time()
    rows = []
    for folder in sorted(root.glob('????-??-??-*'), reverse=True)[:limit]:
        if folder.is_symlink() or not folder.is_dir() or folder.name == latest:
            continue
        path = folder/'report.json'
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024*1024:
            continue
        try:
            report = json.loads(path.read_text(encoding='utf8'))
            if not isinstance(report, dict) or report.get('state') in ('running','awaiting_review','needs_permission','review_changes_requested'):
                continue
            moment = datetime.fromisoformat(report.get('finished') or report.get('started') or report['day'])
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            date = moment.timestamp()
            if now-date < older_than_days*86400:
                continue
            size = 0
            for directory, folders, files in os.walk(folder, followlinks=False):
                folders[:] = [name for name in folders if not (Path(directory)/name).is_symlink()]
                for name in files:
                    item = Path(directory)/name
                    if not item.is_symlink() and item.is_file():
                        size += item.stat().st_size
            rows.append(dict(experiment_id=folder.name, state=report.get('state'), bytes=size))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return dict(candidates=rows, deletion='not performed; owner retention is required', limit=limit)
