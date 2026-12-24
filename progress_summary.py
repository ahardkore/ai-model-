"""User-facing progress explanations derived only from recorded execution facts.

These are deterministic status summaries, not model deliberation or transcripts.
"""


def summarize(stage, title, detail='', result=None, state=None):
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
        status = result.get('status')
        if type(status) is int:
            summary['evidence'] = f'The test process returned exit status {status}.'
            if status == 0:
                summary['uncertainty'] = 'These selected tests passed. That alone does not prove improvement or rule out other regressions.'
            else:
                summary['uncertainty'] = 'A nonzero exit can mean test failures or a runner/environment problem; the output needs inspection.'
        else:
            summary['evidence'] = 'The result did not include a valid process exit status.'
        summary['next'] = ('Record the baseline/candidate comparison and preserve the review artifacts.'
                           if type(status) is int and status == 0 else
                           'Inspect the output; repair only if attempts remain, otherwise report the failure.')
    if stage == 'result' and title.startswith('Baseline'):
        summary['next'] = 'Use this baseline as comparison evidence while requesting a development candidate.'
    if stage == 'complete':
        endings = {
            'needs_permission': ('The proposed impact needs owner review; drafting stopped without granting permission.', 'Review or narrow the task. Destructive host administration is not available through cluster jobs.'),
            'paused': ('The owner paused autonomous work; no additional step was started after the pause checkpoint.', 'Wait for the owner to allow autonomous work, then start a fresh experiment.'),
            'no_change': ('No net source change is being proposed.', 'Keep the baseline and consult the next scheduled task.'),
            'error': ('The experiment reported an error; no automatic deployment occurred.', 'Inspect the error and retained workspace before retrying.'),
            'tests_failed': ('The final candidate did not pass the selected tests.', 'Inspect failed attempts; do not treat this as an improvement.'),
            'awaiting_review': ('A development candidate passed the selected tests and awaits review.', 'Review the diff and run broader tests; deployment still requires your approval.'),
        }
        if state in endings:
            summary['evidence'], summary['next'] = endings[state]
    return summary
