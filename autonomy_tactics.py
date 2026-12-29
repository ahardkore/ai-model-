"""Deterministic mid-task tactic adjustment and owner handoff from recorded feedback.

This module reads only recorded test evidence (test signals, failure kinds and
signatures) plus the configured plan. It never interprets runner output as
instructions, grants permission, or deploys anything. The repair loop asks for
an assessment before each repair attempt; the tactic may restate guidance,
switch to another explicitly configured model, author one bounded helper tool,
or stop and hand the edge case to the owner with structured evidence.
"""
from autonomy_skills import test_signal

TACTICS = ('targeted_repair', 'restate_with_feedback', 'switch_model', 'author_tool', 'escalate')

GUIDANCE = {
    'targeted_repair': 'Targeted repair: address the latest recorded failure with one small, scoped change.',
    'restate_with_feedback': 'Tactic change after repeated failures: restate the goal from the recorded evidence, '
                             'make the smallest change that addresses the latest failure, and do not repeat earlier approaches.',
    'switch_model': 'A different configured model continues this repair. Use only the recorded failures and keep the change scoped.',
    'author_tool': 'A small helper tool may be authored for this task; candidate code may import it from grove_tools/. '
                   'Solve the recorded failure directly if the tool does not help.',
    'escalate': 'The same failure kind persisted across attempts; stop and hand off to the owner with the recorded '
                'evidence instead of spending more repair attempts.',
}

_HANDOFF = {
    'needs_permission': ('review_risky_change', 'The candidate needs owner permission for risky operations before anything can be applied; nothing was applied.'),
    'flaky_tests': ('inspect_flaky_tests', 'Mixed ordinary test outcomes were recorded; inspect the flaky tests before relying on this evidence.'),
    'needs_model_setup': ('configure_model', 'No explicitly configured coding model was available for this task; configure a model in settings before retrying.'),
    'incomplete_evidence': ('inspect_runner_evidence', 'The runner did not return usable evidence; inspect the recorded output and runner before retrying.'),
    'runner_error': ('inspect_runner', 'The isolated runner could not produce usable evidence; inspect Docker or the registered worker before retrying.'),
    'no_tests': ('restore_test_scope', 'No Python unittest tests were discovered; restore an explicit test scope before relying on this result.'),
    'budget_exhausted': ('review_budgets', 'A resource budget was exhausted; review the configured budgets before retrying. This is not evidence of a code failure.'),
    'error': ('inspect_experiment_error', 'The experiment reported an error; inspect the retained evidence before retrying.'),
    'source_conflict': ('rerun_after_source_change', 'Selected source changed during the experiment; rerun against current source before reviewing any candidate.'),
    'reference_conflict': ('inspect_reference_conflict', 'Selected reference files changed in the development workspace; do not trust this candidate.'),
    'acceptance_failed': ('review_acceptance_checks', 'Owner-selected acceptance checks did not pass; inspect the reported requirements.'),
    'heldout_failed': ('inspect_heldout_failure', 'The candidate did not pass the owner-selected held-out tests; inspect the isolated evidence.'),
    'review_changes_requested': ('review_independent_concerns', 'Independent review or reproduction did not approve the candidate; inspect the recorded concerns.'),
}


def _signals(attempts):
    if not isinstance(attempts, (list, tuple)):
        return []
    return [test_signal(item.get('result')) for item in attempts
            if isinstance(item, dict) and isinstance(item.get('result'), dict)]


def assess(attempts, next_attempt, *, alternatives=(), current_model=None, switched=False,
           tool_authored=False, tool_growth=True):
    """Choose the next repair tactic from recorded attempt signals only."""
    signals = _signals(attempts)
    kinds = [signal['kind'] for signal in signals]
    switch_to = None
    for name in alternatives if isinstance(alternatives, (list, tuple)) else ():
        if isinstance(name, str) and name.strip() and name != current_model:
            switch_to = name
            break
    if len(kinds) >= 3 and len(set(kinds[-3:])) == 1 and type(next_attempt) is int and next_attempt > 3:
        tactic = 'escalate'
    elif type(next_attempt) is int and next_attempt <= 2:
        tactic = 'author_tool' if (kinds and kinds[-1] == 'dependency_or_import'
                                   and tool_growth and not tool_authored) else 'targeted_repair'
    elif switch_to and not switched:
        tactic = 'switch_model'
    elif tool_growth and not tool_authored:
        tactic = 'author_tool'
    else:
        tactic = 'restate_with_feedback'
    guidance = GUIDANCE[tactic]
    if tactic == 'restate_with_feedback' and len(kinds) >= 2 and kinds[-1] == kinds[-2]:
        guidance += ' The last two failures share a kind; restrict the change to the smallest fix for that failure.'
    return dict(tactic=tactic, guidance=guidance,
                next_attempt=next_attempt if type(next_attempt) is int else None,
                last_kind=kinds[-1] if kinds else None,
                kind_repeated=len(kinds) >= 2 and kinds[-1] == kinds[-2],
                attempts_seen=len(signals),
                switch_to=switch_to if tactic == 'switch_model' else None)


def feedback_note(assessment):
    """Bounded prompt text describing the chosen tactic; evidence stays untrusted data."""
    if not isinstance(assessment, dict) or assessment.get('tactic') not in TACTICS:
        return ''
    return ('\nAdaptive tactic (' + assessment['tactic'] + '): '
            + ' '.join(str(assessment.get('guidance', GUIDANCE[assessment['tactic']])).split())[:800])


def handoff_for(report):
    """Return a structured owner-action record for edge-case outcomes, else None.

    Normal completions (awaiting_review, no_change) and cooperative stops
    (paused/yielded) need no handoff record; the ordinary report suffices.
    """
    if not isinstance(report, dict):
        return None
    state = report.get('state')
    if not isinstance(state, str):
        return None
    decision = report.get('decision') if isinstance(report.get('decision'), dict) else {}
    reason = decision.get('reason') if isinstance(decision.get('reason'), str) else None
    found = _HANDOFF.get(state)
    if found is None and state == 'tests_failed':
        if reason in ('escalated', 'repeated_failure', 'unchanged_import_failure', 'attempts_exhausted', 'unchanged_repair'):
            found = ('inspect_recorded_failures',
                     'Repair attempts did not produce passing tests; inspect the recorded failures before retrying.')
    if found is None:
        return None
    action, summary = found
    tactics = report.get('tactics')
    trail = ''
    if isinstance(tactics, list) and tactics:
        names = [row.get('tactic') for row in tactics if isinstance(row, dict) and isinstance(row.get('tactic'), str)]
        if names:
            trail = ' Tactics used: ' + ', '.join(names[-4:]) + '.'
    return dict(action=action, summary=(summary + trail)[:500],
                state=state, reason=reason,
                experiment_id=report.get('experiment_id') if isinstance(report.get('experiment_id'), str) else None)
