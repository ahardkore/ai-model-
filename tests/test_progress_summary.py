"""Progress explanations describe observable facts, not inferred model thoughts."""
import unittest
from progress_summary import summarize


class Summaries(unittest.TestCase):
    def test_every_recorded_phase_has_an_explanation(self):
        for stage in ('planning','retrieve','tool','model','files','result','complete'):
            summary=summarize(stage,'Recorded action')
            self.assertEqual(summary['action'],'Recorded action')
            self.assertTrue(all(summary[field] for field in ('why','evidence','uncertainty','next')))
            self.assertIn('not hidden thoughts',summary['label'])

    def test_success_is_not_claimed_as_proven_improvement(self):
        result=summarize('result','Tests returned',result={'status':0})
        self.assertIn('exit status 0',result['evidence'])
        self.assertIn('does not prove improvement',result['uncertainty'])

    def test_failure_does_not_invent_a_diagnosis(self):
        result=summarize('result','Tests returned',result={'status':1,'output':'some output'})
        self.assertIn('environment problem',result['uncertainty'])
        self.assertIn('attempts remain',result['next'])

    def test_missing_status_is_not_a_success(self):
        for status in (None,False,'0'):
            result=summarize('result','Tests returned',result={'status':status})
            self.assertIn('did not include',result['evidence'])

    def test_completion_distinguishes_outcomes(self):
        for state in ('no_change','error','tests_failed','awaiting_review'):
            result=summarize('complete','Done',state=state)
            self.assertNotEqual(result['evidence'],'No new result has been recorded for this step.')
        self.assertIn('approval',summarize('complete','Done',state='awaiting_review')['next'])

    def test_planning_evidence_is_bounded(self):
        self.assertEqual(len(summarize('planning','Selecting','x'*10000)['evidence']),1200)
