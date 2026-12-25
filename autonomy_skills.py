"""Deterministic, bounded decisions from recorded autonomous test evidence.

This is not model deliberation, a correctness score or permission to act.
Runner output is untrusted data; only known exit/status signals drive decisions.
"""
import hashlib
import json
import re


_MISSING = object()
_ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
_MARKERS = (
    re.compile(r'^\s*(FAIL|ERROR):\s*', re.I),
    re.compile(r'\b(?:AssertionError|ModuleNotFoundError|ImportError|SyntaxError|TimeoutError|PermissionError|FileNotFoundError|NameError|TypeError|ValueError|RuntimeError|OSError)\s*:', re.I),
    re.compile(r'No Python unittest tests were discovered|Test time limit reached|Host time limit reached|Cannot connect to the Docker daemon|docker:\s*Error response from daemon', re.I),
)
GUIDANCE = {
    'passed': 'The selected tests passed; this alone does not establish improvement.',
    'assertion_failure': 'Address the recorded assertion and preserve the unchanged reference tests.',
    'test_failure': 'Inspect the recorded failure before proposing a small, scoped repair.',
    'test_error': 'Inspect the recorded test error; it may be a setup or code issue, not an assertion failure.',
    'dependency_or_import': 'Check selected imports and configured dependencies before assuming a code correction is justified.',
    'no_tests': 'No Python unittest tests were discovered; restore an explicit test scope before relying on this result.',
    'runner_timeout': 'The isolated runner timed out; inspect its limits and host load before retrying.',
    'runner_error': 'The isolated runner could not produce usable test evidence; inspect Docker or the registered worker before retrying.',
    'unknown': 'The runner returned an unrecognized exit status; inspect it before drafting or repairing.',
    'invalid': 'The runner did not return a valid integer exit status; no test outcome can be inferred.',
}
UNUSABLE = frozenset(('no_tests', 'runner_timeout', 'runner_error', 'unknown', 'invalid'))
ORDINARY = frozenset(('assertion_failure', 'test_failure'))


def _line(value):
    if not isinstance(value, str):
        return ''
    value = _ANSI.sub('', value).strip()
    return ''.join(char if char.isprintable() or char == '\t' else ' ' for char in value)[:240]


def _evidence(result):
    output = result.get('output') if isinstance(result, dict) else None
    if not isinstance(output, str):
        output = ''
    # Preserve both the beginning (test IDs) and tail (exception details) of a large log.
    output = output[:8000] + ('\n' + output[-8000:] if len(output) > 16000 else output[8000:])
    lines = [_line(line) for line in output.splitlines()]
    selected = []
    recognized = False
    for pattern in _MARKERS:
        for line in lines:
            if line and pattern.search(line) and line not in selected:
                selected.append(line)
                recognized = True
                break
    if not selected:
        selected = [line for line in reversed(lines) if line][:1]
    if not selected and isinstance(result, dict):
        message = _line(result.get('message'))
        if message:
            selected.append(message)
    return selected[:3], recognized


def test_result(value):
    """Keep ordinary runner output; normalize invalid return shapes without losing a failure."""
    if not isinstance(value, dict):
        return dict(status=None, message='Runner did not return a test result object.')
    result = dict(value)
    if type(result.get('status')) is not int:
        result['status'] = None
        if not isinstance(result.get('message'), str):
            result['message'] = 'Runner did not return a valid integer exit status.'
    for key in ('output','message','worker'):
        if key in result and not isinstance(result[key], str):
            result.pop(key)
    return result


def test_signal(result):
    """Classify a recorded result without treating arbitrary output as instructions."""
    status = result.get('status') if isinstance(result, dict) else None
    output = result.get('output', '') if isinstance(result, dict) else ''
    message = result.get('message', '') if isinstance(result, dict) else ''
    output = output if isinstance(output, str) else ''
    message = message if isinstance(message, str) else ''
    text = (output[:8000] + ('\n'+output[-8000:] if len(output)>16000 else output[8000:])).casefold()
    runner_message = message[:1000].casefold()
    evidence, recognized = _evidence(result)
    if type(status) is not int:
        kind = 'invalid'
    elif ('host time limit reached' in runner_message or (status == 124 and 'test time limit reached' in text)):
        kind = 'runner_timeout'
    elif status == 124:
        kind = 'runner_timeout'
    elif (status in (1, 2) and (re.search(r'^\s*no python unittest tests were discovered\.?\s*$', text, re.M)
          or re.search(r'^\s*no python unittest tests were discovered\.?\s*$', runner_message, re.M))):
        kind = 'no_tests'
    elif (status in (125, 126, 127) or status < 0 or (status != 0 and ('cannot connect to the docker daemon' in text
          or 'docker: error response from daemon' in text)) or 'runner failed:' in runner_message
          or 'output limit reached' in runner_message or 'container cleanup could not be confirmed' in runner_message
          or (status == 0 and 'tests failed or the container could not start' in runner_message)):
        kind = 'runner_error'
    elif status == 0:
        kind = 'passed'
    elif status != 1:
        kind = 'unknown'
    elif re.search(r'\b(?:modulenotfounderror|importerror)\s*:', text):
        kind = 'dependency_or_import'
    elif (re.search(r'^\s*error:\s*', text, re.M) or
          re.search(r'\bfailed\s*\(errors=[1-9]\d*\)', text)):
        kind = 'test_error'
    elif re.search(r'^\s*fail:\s*|\bassertionerror\s*:', text, re.M):
        kind = 'assertion_failure'
    elif re.search(r'\b(?:syntaxerror|nameerror|typeerror|valueerror|runtimeerror|oserror|permissionerror|filenotfounderror)\s*:', text):
        kind = 'test_error'
    else:
        kind = 'test_failure'
    if kind in UNUSABLE and message and _line(message) and _line(message) not in evidence:
        evidence.insert(0,_line(message));evidence=evidence[:3]
    signal = dict(kind=kind, repairable=kind in ('assertion_failure','test_failure','test_error','dependency_or_import'),
                  guidance=GUIDANCE[kind], evidence=evidence if kind != 'passed' else [])
    if type(status) is int:
        signal['status'] = status
    if kind in ('assertion_failure','test_failure','test_error','dependency_or_import') and recognized and evidence:
        from autonomy_evidence import failure_signature
        signal['signature'] = failure_signature(kind,evidence)
    return signal


def ordinary_failure(result):
    """Only an ordinary unittest failure (or a generic injected status 1) is reproduction evidence."""
    return test_signal(result)['kind'] in ORDINARY


def decision(baseline, candidate=_MISSING, attempts=(), max_attempts=None):
    """Recommend a bounded next action from baseline/candidate evidence only."""
    before = test_signal(baseline)
    result = dict(action='draft', reason='baseline_passed' if before['kind'] == 'passed' else 'baseline_failure',
                  guidance='Use the baseline as comparison evidence; propose only a scoped, justified change.', baseline=before)
    if before['kind'] in UNUSABLE:
        result.update(action='stop', reason='baseline_'+before['kind'], guidance=before['guidance'])
        return result
    if before['kind'] != 'passed':
        result['guidance'] = 'The baseline failed; reproduce a justified defect before treating a candidate as a correction.'
    if candidate is _MISSING:
        return result
    after = test_signal(candidate)
    result['candidate'] = after
    if after['kind'] in UNUSABLE:
        result.update(action='stop', reason='candidate_'+after['kind'], guidance=after['guidance'])
    elif after['kind'] == 'passed':
        result.update(action='review', reason='baseline_failure_resolved' if before['kind'] != 'passed' else 'both_passed',
                      guidance='Review the diff and independent evidence. Passing selected tests alone does not prove improvement.')
    elif before['kind'] == after['kind'] == 'dependency_or_import' and before.get('signature') and before.get('signature') == after.get('signature'):
        result.update(action='stop', reason='unchanged_import_failure',
                      guidance='The same import failure remains. Inspect selected imports and configured dependencies before another model repair.')
    else:
        result.update(action='repair', reason='candidate_regression' if before['kind'] == 'passed' else 'candidate_failure',
                      guidance=after['guidance'])
        if isinstance(attempts, (list, tuple)) and len(attempts) >= 2 and after.get('signature'):
            prior = [test_signal(item.get('result')) for item in attempts[:-1] if isinstance(item, dict)]
            if any(item.get('signature') == after['signature'] for item in prior):
                result.update(action='stop', reason='repeated_failure',
                              guidance='Candidate attempts produced the same recorded failure. Inspect the evidence instead of repeating that approach.')
        if (result['action'] == 'repair' and type(max_attempts) is int and isinstance(attempts, (list, tuple))
                and len(attempts) >= max_attempts):
            result.update(action='stop', reason='attempts_exhausted',
                          guidance='The configured repair budget is exhausted; inspect the recorded failure before another experiment.')
    return result


def decision_state(value):
    if not isinstance(value, dict):
        return None
    reason = value.get('reason')
    if not isinstance(reason, str):
        return None
    if reason.startswith('flaky_') or reason == 'flaky_tests':
        return 'flaky_tests'
    if reason == 'heldout_failed':
        return 'heldout_failed'
    if reason == 'acceptance_failed':
        return 'acceptance_failed'
    if reason.endswith('_no_tests'):
        return 'no_tests'
    if reason.endswith(('_runner_timeout','_runner_error')):
        return 'runner_error'
    if reason.endswith(('_invalid','_unknown')):
        return 'incomplete_evidence'
    return None


def public_signal(value):
    if not isinstance(value, dict):
        return None
    result = {}
    for key, maximum in (('kind',40),('guidance',300),('signature',20)):
        if isinstance(value.get(key), str):
            result[key] = value[key][:maximum]
    if type(value.get('status')) is int:
        result['status'] = value['status']
    if type(value.get('repairable')) is bool:
        result['repairable'] = value['repairable']
    if isinstance(value.get('evidence'), list):
        result['evidence'] = [_line(item) for item in value['evidence'][:3] if isinstance(item, str) and _line(item)]
    return result


def public_decision(value):
    if not isinstance(value, dict):
        return None
    result = {}
    for key, maximum in (('action',30),('reason',60),('guidance',300)):
        if isinstance(value.get(key), str):
            result[key] = value[key][:maximum]
    for key in ('baseline','candidate'):
        signal = public_signal(value.get(key))
        if signal:
            result[key] = signal
    return result or None


def short_signal(value):
    signal = public_signal(value)
    if not signal:
        return None
    result = {key:signal[key] for key in ('kind','status','signature') if key in signal}
    if signal.get('evidence'):
        result['evidence'] = [line[:120] for line in signal['evidence'][:2]]
    return result


def prompt_result(result):
    """A bounded, valid JSON context for model requests; never raw commands."""
    if not isinstance(result, dict):
        return {}
    data = {}
    if type(result.get('status')) is int:
        data['status'] = result['status']
    for key, maximum in (('output',1000),('message',300),('worker',120)):
        if isinstance(result.get(key), str) and result[key]:
            data[key] = result[key][-maximum:] if key == 'output' else result[key][:maximum]
    signal = short_signal(test_signal(result))
    if signal:
        data['signal'] = signal
    return data


def prompt_attempts(attempts):
    if not isinstance(attempts, (list, tuple)):
        return []
    result = []
    for item in attempts[-3:]:
        if not isinstance(item, dict) or type(item.get('number')) is not int:
            continue
        signal = short_signal(test_signal(item.get('result')))
        if signal:
            result.append(dict(number=item['number'], signal=signal))
    return result


def prompt_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def benchmark_issue(benchmark):
    if not isinstance(benchmark, dict) or not isinstance(benchmark.get('samples'), list):
        return None
    for sample in benchmark['samples']:
        if not isinstance(sample, dict):
            continue
        signal = sample.get('signal') if isinstance(sample.get('signal'), dict) else test_signal(sample)
        if signal.get('kind') in UNUSABLE:
            result=dict(signal)
            if not isinstance(result.get('guidance'),str):
                result['guidance']=GUIDANCE[signal['kind']]
            if type(sample.get('status')) is int:
                result['status']=sample['status']
            return result
    return None


def final_decision(value, state, stop_reason=None):
    """Make a terminal state explicit; never replace recorded test signals."""
    result = public_decision(value) or {}
    messages = {
        'no_change': 'No net source change is being proposed; keep the baseline and inspect the next scoped task.',
        'error': 'The experiment reported an error; inspect the retained evidence before retrying.',
        'budget_exhausted': 'The resource budget was exhausted; this is not evidence of a model or code failure.',
        'no_reproduction': 'No ordinary baseline regression was observed; no correction was drafted.',
        'flaky_tests': 'Mixed ordinary outcomes were observed; inspect flaky tests before relying on this evidence.',
        'heldout_failed': 'The candidate did not pass the owner-selected held-out suite; inspect the isolated evidence.',
        'acceptance_failed': 'Owner acceptance checks did not pass; inspect the explicit requirements.',
        'no_tests': 'No Python unittest tests were discovered; restore an explicit test scope before relying on this result.',
        'runner_error': 'The isolated runner could not produce usable evidence; inspect Docker or the registered worker before retrying.',
        'incomplete_evidence': 'The runner did not return usable evidence; inspect the recorded output before retrying.',
        'needs_permission': 'Possible consequential impact needs owner review; no permission was granted.',
        'source_conflict': 'Selected source changed during the experiment; rerun against current source before reviewing it.',
        'reference_conflict': 'Selected reference files changed in the development workspace; do not trust this candidate.',
        'review_changes_requested': 'Independent review or reproduction did not approve the candidate; inspect the recorded evidence.',
        'paused': 'The owner paused or controls were unavailable; no additional step was started after the checkpoint.',
        'yielded': 'Idle work yielded at a checkpoint; no additional step was started and evidence is retained.',
    }
    if state in messages:
        if ((state in ('no_tests','runner_error','incomplete_evidence') and decision_state(result) == state) or
                (state == 'no_reproduction' and result.get('reason') == state and result.get('guidance'))):
            result['action'] = 'stop'
        else:
            result.update(action='stop', reason=stop_reason if state in ('paused','yielded') and isinstance(stop_reason,str) else state,
                          guidance=messages[state])
    return result or None
