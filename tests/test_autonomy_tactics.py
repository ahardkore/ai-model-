"""Deterministic tactic ladder and owner handoff from recorded feedback only."""
import unittest

from autonomy_tactics import assess, feedback_note, handoff_for


def attempt(number, output, status=1):
    return dict(number=number, result=dict(status=status, output=output))


ASSERTION = 'FAIL: test_x (test_mod)\nAssertionError: 1 != 2'
IMPORT = 'ERROR: test_x (test_mod)\nModuleNotFoundError: No module named missing_dep'


class Tactics(unittest.TestCase):
    def test_first_repair_is_targeted(self):
        result = assess([attempt(1, ASSERTION)], 2)
        self.assertEqual(result['tactic'], 'targeted_repair')
        self.assertEqual(result['last_kind'], 'assertion_failure')
        self.assertIsNone(result['switch_to'])

    def test_import_failure_offers_tool_authoring_first(self):
        result = assess([attempt(1, IMPORT)], 2)
        self.assertEqual(result['tactic'], 'author_tool')
        disabled = assess([attempt(1, IMPORT)], 2, tool_growth=False)
        self.assertEqual(disabled['tactic'], 'targeted_repair')

    def test_third_attempt_switches_model_when_alternative_configured(self):
        attempts = [attempt(1, ASSERTION), attempt(2, 'FAIL: test_y\nAssertionError: 3 != 4')]
        result = assess(attempts, 3, alternatives=['other-model'], current_model='main-model')
        self.assertEqual(result['tactic'], 'switch_model')
        self.assertEqual(result['switch_to'], 'other-model')
        already = assess(attempts, 3, alternatives=['other-model'], current_model='main-model', switched=True)
        self.assertEqual(already['tactic'], 'author_tool')
        same_only = assess(attempts, 3, alternatives=['main-model'], current_model='main-model')
        self.assertNotEqual(same_only['tactic'], 'switch_model')

    def test_tool_then_restate_when_stuck_on_same_kind(self):
        attempts = [attempt(1, ASSERTION), attempt(2, 'FAIL: test_y\nAssertionError: 3 != 4')]
        authored = assess(attempts, 3, tool_authored=True)
        self.assertEqual(authored['tactic'], 'restate_with_feedback')
        self.assertTrue(authored['kind_repeated'])
        self.assertIn('smallest fix', authored['guidance'])

    def test_escalate_only_beyond_current_attempt_cap(self):
        attempts = [attempt(1, ASSERTION), attempt(2, ASSERTION), attempt(3, ASSERTION)]
        self.assertEqual(assess(attempts, 4)['tactic'], 'escalate')
        self.assertEqual(assess(attempts, 3)['tactic'], 'author_tool')

    def test_assessment_tolerates_malformed_attempts(self):
        result = assess([None, 'x', dict(number=1)], 2)
        self.assertEqual(result['tactic'], 'targeted_repair')
        self.assertEqual(result['attempts_seen'], 0)
        self.assertEqual(feedback_note(None), '')
        self.assertLessEqual(len(feedback_note(result)), 900)

    def test_feedback_note_names_tactic_and_guidance(self):
        note = feedback_note(assess([attempt(1, ASSERTION)], 2))
        self.assertIn('targeted_repair', note)
        self.assertIn('scoped', note)


class Handoff(unittest.TestCase):
    def test_normal_outcomes_need_no_handoff(self):
        for state in ('awaiting_review', 'no_change', 'running', 'paused', 'yielded', 'no_reproduction'):
            self.assertIsNone(handoff_for(dict(state=state)), state)

    def test_edge_cases_produce_owner_actions(self):
        cases = [
            (dict(state='needs_permission'), 'review_risky_change'),
            (dict(state='flaky_tests'), 'inspect_flaky_tests'),
            (dict(state='needs_model_setup'), 'configure_model'),
            (dict(state='runner_error'), 'inspect_runner'),
            (dict(state='no_tests'), 'restore_test_scope'),
            (dict(state='budget_exhausted'), 'review_budgets'),
            (dict(state='error'), 'inspect_experiment_error'),
            (dict(state='source_conflict'), 'rerun_after_source_change'),
            (dict(state='acceptance_failed'), 'review_acceptance_checks'),
        ]
        for report, action in cases:
            handoff = handoff_for(report)
            self.assertIsNotNone(handoff, report)
            self.assertEqual(handoff['action'], action)
            self.assertLessEqual(len(handoff['summary']), 500)

    def test_failed_repairs_hand_off_with_tactic_trail(self):
        report = dict(state='tests_failed', experiment_id='2026-12-22-abcdef012345',
                      decision=dict(action='stop', reason='attempts_exhausted'),
                      tactics=[dict(tactic='targeted_repair'), dict(tactic='switch_model')])
        handoff = handoff_for(report)
        self.assertEqual(handoff['action'], 'inspect_recorded_failures')
        self.assertIn('switch_model', handoff['summary'])
        plain = handoff_for(dict(state='tests_failed', decision=dict(reason='candidate_regression')))
        self.assertIsNone(plain)

    def test_malformed_reports_are_safe(self):
        self.assertIsNone(handoff_for(None))
        self.assertIsNone(handoff_for({}))
        self.assertIsNone(handoff_for(dict(state=3)))


if __name__ == '__main__':
    unittest.main()
