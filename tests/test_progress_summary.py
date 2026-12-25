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
        self.assertNotIn('requesting a development candidate',summarize('result','Baseline test result')['next'])

    def test_known_runner_faults_stop_without_a_code_diagnosis(self):
        baseline=summarize('result','Baseline test result',result={'status':2,'output':'No Python unittest tests were discovered.'})
        self.assertIn('Stop before drafting',baseline['next']);self.assertIn('not evidence of a code regression',baseline['uncertainty'])
        candidate=summarize('result','Candidate test result',result={'status':124})
        self.assertIn('Stop repair',candidate['next']);self.assertIn('runner timeout',candidate['evidence'])
        self.assertIn('not a model',summarize('complete','Done',state='runner_error')['evidence'])

    def test_completion_distinguishes_outcomes(self):
        for state in ('no_change','error','tests_failed','awaiting_review'):
            result=summarize('complete','Done',state=state)
            self.assertNotEqual(result['evidence'],'No new result has been recorded for this step.')
        self.assertIn('approval',summarize('complete','Done',state='awaiting_review')['next'])

    def test_owner_pause_and_idle_yields_are_not_confused(self):
        owner=summarize('complete','Done',state='paused',stop_reason='owner_paused')
        self.assertIn('owner paused',owner['evidence'])
        unavailable=summarize('complete','Done',state='paused',stop_reason='owner_control_unavailable')
        self.assertIn('could not be read',unavailable['evidence'])
        for reason,phrase in (('waiting_for_idle','Dashboard activity'),('disabled','was disabled'),
                              ('activity_unavailable','could not be confirmed'),('idle_conditions','older report')):
            with self.subTest(reason=reason):
                summary=summarize('complete','Done',state='yielded',stop_reason=reason)
                self.assertIn(phrase,summary['evidence'])
                self.assertNotIn('owner paused',summary['evidence'])
        legacy=summarize('complete','Done','Idle work yielded because inactivity could not be confirmed.',state='paused')
        self.assertIn('older report',legacy['evidence'])

    def test_planning_evidence_is_bounded(self):
        self.assertEqual(len(summarize('planning','Selecting','x'*10000)['evidence']),1200)
