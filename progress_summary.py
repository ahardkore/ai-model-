"""User-facing progress explanations derived only from recorded execution facts.

These are deterministic status summaries, not model deliberation or transcripts.
"""
from autonomy_skills import UNUSABLE, test_signal


LEGACY_IDLE_MESSAGES = frozenset((
    'Idle work yielded to user activity or disabled settings.',
    'Idle work yielded because inactivity could not be confirmed.',
))


def legacy_idle_reason(message):
    # The old checkpoint could misclassify activity/disabled as unconfirmed.
    # Keep the ambiguity explicit; never infer which condition actually applied.
    return 'idle_conditions' if isinstance(message, str) and message in LEGACY_IDLE_MESSAGES else None


def normalize_yield(report):
    """Correct known legacy idle labels for views only; never rewrite evidence."""
    if not isinstance(report, dict) or report.get('state') != 'paused' or report.get('stop_reason'):
        return report
    message = next((value for value in (report.get('error'), report.get('message')) if legacy_idle_reason(value)), None)
    reason = legacy_idle_reason(message)
    if not reason:
        return report
    data = dict(report, state='yielded', stop_reason=reason)
    if not data.get('message'):
        data['message'] = message
    if data.get('current_step') == 'Experiment: paused':
        data['current_step'] = 'Experiment: yielded'
    if isinstance(data.get('current_summary'), dict) and data['current_summary'].get('action') == 'Experiment: paused':
        data['current_summary'] = summarize('complete', 'Experiment: yielded', message, state='yielded', stop_reason=reason)
    if isinstance(data.get('events'), list):
        data['events'] = [dict(event, title='Experiment: yielded', summary=summarize(
            'complete', 'Experiment: yielded', event.get('detail', message), state='yielded', stop_reason=reason))
            if isinstance(event, dict) and event.get('stage') == 'complete' and event.get('title') == 'Experiment: paused'
            else event for event in data['events']]
    return data


def summarize(stage, title, detail='', result=None, state=None, stop_reason=None):
    if state == 'paused' and not stop_reason:
        stop_reason = legacy_idle_reason(detail)
        if stop_reason:
            state = 'yielded'
    summary = dict(label='Progress summary — not hidden thoughts', action=title,
                   evidence='No new result has been recorded for this step.',
                   uncertainty='Selected-file tests cannot establish application-wide correctness.')
    steps = {
        'planning': ('Choose a small task using the configured backlog and available experiment evidence.',
                     'Read the selected implementation and reference files.'),
        'retrieve': ('Gather the exact selected source context before asking for a change.',
                     'Run the unchanged baseline tests in the existing isolated runner.'),
        'tool': ('Measure behavior with the configured tests instead of relying on a model claim.',
                 'Inspect the recorded exit status and test output when the runner returns.'),
        'model': ('Ask the configured model for a development candidate; this does not change running Grove.',
                  'Validate the returned file contents, then test the development copy.'),
        'files': ('Apply the proposed contents only to the separate development workspace.',
                  'Run the candidate against the selected tests.'),
        'result': ('Use the actual test outcome to decide the next development step.',
                   'Compare with the baseline; a failed candidate may receive a bounded repair.'),
        'proposal': ('Prepare or publish an evidence-backed draft PR without merging or deploying.',
                     'Review the draft and full repository CI; publication failures can be retried safely.'),
        'complete': ('Finish this experiment and retain its evidence for review.',
                     'Review the diff and independent tests before any deployment.'),
    }
    summary['why'], summary['next'] = steps.get(stage, ('Record this execution event.', 'Wait for the next recorded event.'))
    if stage in ('planning', 'retrieve') and detail:
        summary['evidence'] = str(detail)[:1200]
    if isinstance(result, dict):
        signal=test_signal(result)
        status = result.get('status')
        if type(status) is int:
            summary['evidence'] = f'The test process returned exit status {status}.'
            if signal['kind'] == 'passed':
                summary['uncertainty'] = 'These selected tests passed. That alone does not prove improvement or rule out other regressions.'
            elif signal['kind'] in UNUSABLE:
                summary['evidence'] += ' Recorded signal: '+signal['kind'].replace('_',' ')+'.'
                summary['uncertainty'] = 'The runner did not produce usable test evidence; this is not evidence of a code regression.'
            elif signal['kind'] == 'assertion_failure':
                summary['uncertainty'] = 'The selected output reports an assertion failure; it does not establish the root cause.'
            elif signal['kind'] == 'dependency_or_import':
                summary['uncertainty'] = 'The selected output reports an import failure; inspect the scope and configured dependencies before assuming a code defect.'
            elif signal['kind'] == 'test_error':
                summary['uncertainty'] = 'The selected output reports a test/setup error; it does not establish a code defect.'
            else:
                summary['uncertainty'] = 'A nonzero exit can mean test failures or a runner/environment problem; the output needs inspection.'
        else:
            summary['evidence'] = 'The result did not include a valid process exit status.'
            summary['uncertainty'] = 'No test outcome can be inferred from missing or invalid status evidence.'
        if signal['kind'] in UNUSABLE:
            summary['next'] = ('Stop before drafting; '+signal['guidance'] if title.startswith('Baseline') else
                               'Stop repair; '+signal['guidance'])
        else:
            summary['next'] = ('Record the baseline/candidate comparison and preserve the review artifacts.'
                               if signal['kind'] == 'passed' else
                               'Inspect the output; repair only if attempts remain, otherwise report the failure.')
    if stage == 'result' and title.startswith('Baseline') and isinstance(result,dict) and test_signal(result)['kind'] not in UNUSABLE:
        summary['next'] = 'Use this baseline as comparison evidence while requesting a development candidate.'
    if stage == 'complete':
        endings = {
            'needs_permission': ('The proposed impact needs owner review; drafting stopped without granting permission.', 'Review or narrow the task. Destructive host administration is not available through cluster jobs.'),
            'paused': ('The owner paused autonomous work; no additional step was started after the pause checkpoint.', 'Allow work, then use --resume-experiment to continue matching evidence or start fresh explicitly.'),
            'yielded': ('Idle work yielded at a checkpoint; no additional step was started.', 'A later idle invocation resumes matching checkpoints by default; a manual invocation starts fresh unless explicitly resumed.'),
            'flaky_tests': ('Mixed ordinary outcomes were observed; this is not stable evidence.', 'Inspect the flaky tests and runner before relying on this comparison.'),
            'heldout_failed': ('The candidate did not pass the owner-selected held-out suite.', 'Inspect the isolated held-out evidence; do not treat this as an improvement.'),
            'acceptance_failed': ('Owner-selected acceptance or workflow checks did not pass.', 'Inspect the recorded requirements and static issues.'),
            'reference_conflict': ('Selected reference files changed in the development workspace.', 'Do not trust this candidate; restore immutable references and rerun.'),
            'no_change': ('No net source change is being proposed.', 'Keep the baseline and consult the next scheduled task.'),
            'error': ('The experiment reported an error; no automatic deployment occurred.', 'Inspect the error and retained workspace before retrying.'),
            'no_tests': ('No Python unittest tests were discovered; this is not a passing result or a code regression.', 'Select an explicit test scope and rerun; inspect the saved runner output.'),
            'runner_error': ('The isolated runner could not produce usable evidence; this is not a model or code failure.', 'Inspect Docker or the registered worker and retry after the operational issue is resolved.'),
            'incomplete_evidence': ('The runner did not return usable test evidence.', 'Inspect the recorded output and exit status before retrying.'),
            'no_reproduction': ('No ordinary baseline regression was observed; no correction was drafted.', 'Inspect the proposed regression and selected scope before retrying.'),
            'budget_exhausted': ('The resource budget was exhausted; this is not a model failure.', 'Inspect the recorded budget and retry when resources are available.'),
            'tests_failed': ('The final candidate did not pass the selected tests.', 'Inspect failed attempts; do not treat this as an improvement.'),
            'awaiting_review': ('A development candidate passed the selected tests and awaits review.', 'Review the diff and run broader tests; deployment still requires your approval.'),
        }
        if state == 'paused' and stop_reason == 'owner_control_unavailable':
            endings['paused'] = ('Owner controls could not be read; autonomous work stopped rather than assuming it was allowed.', 'Set Pause or Resume explicitly to restore owner controls; then inspect and resume matching evidence or start fresh.')
        if state == 'yielded':
            reasons = {
                'waiting_for_idle': ('Dashboard activity returned; idle work yielded at a checkpoint. No additional step was started.', 'Wait for dashboard inactivity; a later idle launch resumes matching evidence within the daily budget.'),
                'disabled': ('Idle work was disabled; no additional step was started after the checkpoint.', 'Re-enable idle work in Settings if desired; a later launch resumes matching evidence.'),
                'activity_unavailable': ('Dashboard inactivity could not be confirmed; idle work yielded at a checkpoint.', 'Interact with Grove to restore its activity marker; inspect local state if it remains unavailable. A later launch resumes matching evidence.'),
                'idle_conditions': ('An older report records an idle yield, but does not reliably distinguish user activity, disabled settings and unconfirmed inactivity.', 'Check current idle settings and dashboard activity; older reports without checkpoints start fresh.'),
            }
            if stop_reason in reasons:
                endings['yielded'] = reasons[stop_reason]
        if state in endings:
            summary['evidence'], summary['next'] = endings[state]
    return summary
