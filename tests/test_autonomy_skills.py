"""Autonomous decisions use bounded, observable evidence; no model or Docker."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from autonomy_skills import (benchmark_issue, decision, ordinary_failure, prompt_attempts, prompt_json,
                             public_decision, short_signal, test_result, test_signal)
from autonomy_store import Store
from daily_improvement import experiment
from improvement_planner import comparison, lessons, select_task, source_digest, task_id


FAILURE = 'FAIL: test_boundary (test_app.Boundary)\nAssertionError: expected 3 got 2\n'
OTHER = 'FAIL: test_boundary (test_app.Boundary)\nAssertionError: expected 3 got 4\n'
IMPORT = 'ERROR: test_scope (test_app.Boundary)\nModuleNotFoundError: No module named missing\n'
NO_TESTS = 'No Python unittest tests were discovered.\n'


class Signals(unittest.TestCase):
    def test_ordinary_failures_are_distinct_from_runner_or_setup_failures(self):
        self.assertTrue(ordinary_failure({'status':1,'output':'synthetic'}))
        self.assertTrue(ordinary_failure({'status':1,'output':FAILURE}))
        self.assertEqual(test_signal({'status':1,'output':FAILURE})['kind'],'assertion_failure')
        self.assertEqual(test_signal({'status':1,'output':IMPORT})['kind'],'dependency_or_import')
        self.assertFalse(ordinary_failure({'status':1,'output':IMPORT}))
        self.assertFalse(ordinary_failure({'status':1,'output':'ERROR: test_setup (test_app.Boundary)'}))
        self.assertFalse(ordinary_failure({'status':2,'output':NO_TESTS}))
        self.assertFalse(ordinary_failure({'status':125,'output':'docker: Error response from daemon'}))
        self.assertFalse(ordinary_failure({'status':None}))

    def test_runner_signals_are_explicit_and_do_not_claim_a_code_regression(self):
        for result, kind in (({'status':2,'output':NO_TESTS},'no_tests'),
                             ({'status':1,'message':NO_TESTS},'no_tests'),
                             ({'status':2,'output':'unexpected'},'unknown'),
                             ({'status':124,'output':'Test time limit reached'},'runner_timeout'),
                             ({'status':0,'message':'Host time limit reached.'},'runner_timeout'),
                             ({'status':0,'message':'Output limit reached.'},'runner_error'),
                             ({'status':0,'message':'Tests failed or the container could not start.'},'runner_error'),
                             ({'status':0,'message':'Container cleanup could not be confirmed; check Docker.'},'runner_error'),
                             ({'status':125,'output':'docker: Error response from daemon'},'runner_error'),
                             ({'status':127,'output':'docker: not found'},'runner_error'),
                             ({'status':-9},'runner_error'), ({'status':False},'invalid'), ({'status':'0'},'invalid')):
            with self.subTest(result=result):
                signal=test_signal(result)
                self.assertEqual(signal['kind'],kind)
                self.assertFalse(signal['repairable'])
                self.assertEqual(decision({'status':0},result)['action'],'stop')
        self.assertEqual(test_signal({'status':0,'output':'Cannot connect to the Docker daemon'})['kind'],'passed')
        self.assertEqual(test_signal({'status':1,'output':'FAILED (errors=1)'})['kind'],'test_error')
        self.assertEqual(test_signal({'status':1,'output':'FAILED (failures=1)'})['kind'],'test_failure')

    def test_signatures_require_recognized_failure_and_distinguish_messages(self):
        first=test_signal({'status':1,'output':FAILURE})
        same=test_signal({'status':1,'output':'prefix\n'+FAILURE})
        different=test_signal({'status':1,'output':OTHER})
        self.assertEqual(first['signature'],same['signature'])
        self.assertNotEqual(first['signature'],different['signature'])
        self.assertNotIn('signature',test_signal({'status':1,'output':'failed'}))
        self.assertEqual(decision({'status':0},{'status':1,'output':'failed'},
                                   [{'result':{'status':1,'output':'failed'}},{'result':{'status':1,'output':'failed'}}],3)['action'],'repair')

    def test_repetition_budget_and_import_failure_are_distinguished(self):
        attempts=[{'result':{'status':1,'output':FAILURE}},{'result':{'status':1,'output':FAILURE}}]
        result=decision({'status':0},attempts[-1]['result'],attempts,3)
        self.assertEqual(result['reason'],'repeated_failure')
        self.assertEqual(result['action'],'stop')
        result=decision({'status':0},{'status':1,'output':OTHER},[attempts[0],{'result':{'status':1,'output':OTHER}}],3)
        self.assertEqual(result['action'],'repair')
        self.assertEqual(decision({'status':0},{'status':1,'output':OTHER},[{'result':{'status':1,'output':OTHER}}],1)['reason'],
                         'attempts_exhausted')
        self.assertEqual(decision({'status':1,'output':IMPORT},{'status':1,'output':IMPORT})['reason'],'unchanged_import_failure')
        self.assertEqual(decision({'status':0},{'status':1,'output':IMPORT})['action'],'repair')

    def test_comparison_never_calls_runner_faults_improvement_or_regression(self):
        for baseline,candidate,outcome in (({'status':125},{'status':0},'runner_evidence_unavailable'),
                                           ({'status':0},{'status':2,'output':NO_TESTS},'no_tests_discovered'),
                                           ({'status':0},{'status':None},'incomplete_test_evidence'),
                                           ({'status':0},{'status':1,'output':FAILURE},'regression_on_selected_tests'),
                                           ({'status':1,'output':FAILURE},{'status':0},'baseline_failure_resolved_on_selected_tests')):
            with self.subTest(outcome=outcome):
                self.assertEqual(comparison(baseline,candidate,1,2)['outcome'],outcome)

    def test_untrusted_output_and_public_fields_are_bounded(self):
        result={'status':1,'output':'\x1b[31m'+FAILURE+'\x1b[0m'+'x'*20000+'\nAssertionError: tail detail\n',
                'message':'private'*1000,'worker':'worker'}
        signal=test_signal(result)
        self.assertTrue(all(len(line)<=240 for line in signal['evidence']))
        self.assertNotIn('\x1b',json.dumps(signal))
        self.assertIn('AssertionError: expected 3 got 2',signal['evidence'])
        public=public_decision(dict(action='x'*100,reason='y'*100,guidance='z'*1000,baseline=signal,secret='omit'))
        self.assertNotIn('secret',public);self.assertEqual(len(public['action']),30);self.assertEqual(len(public['guidance']),300)
        self.assertTrue(all(len(line)<=240 for line in public['baseline']['evidence']))
        self.assertLessEqual(len(short_signal(signal)['evidence'][0]),120)
        self.assertIsNone(test_result(None)['status'])
        self.assertIsNone(test_result({'status':'0'})['status'])
        self.assertEqual(len(prompt_attempts([{'number':i,'result':{'status':1,'output':FAILURE}} for i in range(6)])),3)

    def test_benchmark_issues_are_identified_from_bounded_samples(self):
        self.assertIsNone(benchmark_issue({'samples':[{'status':0},{'status':1,'signal':{'kind':'test_failure'}}]}))
        self.assertEqual(benchmark_issue({'samples':[{'status':124,'signal':{'kind':'runner_timeout','guidance':'timeout'}}]})['kind'],
                         'runner_timeout')
        self.assertIsNone(benchmark_issue({'samples':[None]}))


class Decisions(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.source=self.base/'source';self.source.mkdir()
        (self.source/'a.py').write_text('x = 1\n');(self.source/'test_reference.py').write_text('# reference\n')
        self.root=self.base/'runs'
        self.plan=dict(max_attempts=3,tasks=[dict(goal='Correct a boundary',targets=['a.py'],references=['test_reference.py'])])
        self.draft=Mock(return_value={'a.py':'x = 2\n'});self.draft.model='configured'
        self.now=datetime(2026,12,22,tzinfo=timezone.utc)

    def run_experiment(self,test,plan=None):
        return experiment(self.source,self.root,plan or self.plan,self.draft,test,now=self.now)

    def enhanced(self):
        self.plan.update(evidence_workflow=True,benchmark_repetitions=2)
        self.draft.propose_regression.return_value=dict(test='import unittest\n',rationale='A boundary',expected_failure='x is 1')
        self.draft.review_candidate.return_value=dict(verdict='approve',requires_owner_permission=False,concerns=[])

    def test_baseline_no_tests_stops_before_drafting_and_is_not_a_model_failure(self):
        test=Mock(return_value={'status':2,'output':NO_TESTS})
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'no_tests');self.assertEqual(report['decision']['reason'],'baseline_no_tests')
        self.assertEqual(report['baseline']['output'],NO_TESTS);self.assertEqual(test.call_count,1)
        self.draft.assert_not_called();self.assertEqual(Store(self.root).rows('model-measurement'),[])
        self.assertEqual(Store(self.root).rows('regression'),[])

    def test_candidate_runner_failure_retains_diff_and_does_not_repair_or_penalize_model(self):
        test=Mock(side_effect=[{'status':0},{'status':125,'output':'docker: Error response from daemon'}])
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'runner_error');self.assertEqual(report['decision']['reason'],'candidate_runner_error')
        self.assertEqual(len(report['attempts']),1);self.assertEqual(test.call_count,2);self.draft.assert_called_once()
        self.assertIn('+x = 2',Path(report['diff']).read_text());self.assertEqual((self.source/'a.py').read_text(),'x = 1\n')
        self.assertEqual(Store(self.root).rows('model-measurement'),[]);self.assertEqual(Store(self.root).rows('regression'),[])

    def test_invalid_candidate_result_is_incomplete_not_a_failure(self):
        report=self.run_experiment(Mock(side_effect=[{'status':0},None]))
        self.assertEqual(report['state'],'incomplete_evidence');self.assertEqual(report['candidate']['status'],None)
        self.assertEqual(report['decision']['reason'],'candidate_invalid');self.assertEqual(Store(self.root).rows('model-measurement'),[])

    def test_budget_exhaustion_is_not_a_model_failure(self):
        from autonomy_runtime import BudgetExhausted
        test=Mock(side_effect=BudgetExhausted('Daily resource budget exhausted'))
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'budget_exhausted');self.assertEqual(report['decision']['reason'],'budget_exhausted')
        self.assertEqual(Store(self.root).rows('model-measurement'),[]);self.assertEqual(Store(self.root).rows('regression'),[])

    def test_runner_exception_is_distinct_from_model_error(self):
        test=Mock(side_effect=[{'status':0},ValueError('registered worker unavailable')])
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'runner_error');self.assertIn('registered worker',report['error'])
        self.assertEqual(Store(self.root).rows('model-measurement'),[])
        self.assertEqual(Store(self.root).rows('regression')[0]['origin'],'runner:ValueError')

    def test_repeated_recognized_failure_stops_before_third_attempt(self):
        self.draft.side_effect=[{'a.py':'x = 2\n'},{'a.py':'x = 3\n'},{'a.py':'x = 4\n'}]
        test=Mock(side_effect=[{'status':0},{'status':1,'output':FAILURE},{'status':1,'output':FAILURE}])
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'tests_failed');self.assertEqual(report['decision']['reason'],'repeated_failure')
        self.assertEqual(len(report['attempts']),2);self.assertEqual(test.call_count,3);self.assertEqual(self.draft.call_count,2)
        self.assertIn('same recorded failure',report['repair_note'])
        self.assertFalse(Store(self.root).rows('model-measurement')[0]['passed'])

    def test_repair_receives_earlier_failures_and_latest_evidence(self):
        self.draft.side_effect=[{'a.py':'x = 2\n'},{'a.py':'x = 3\n'},{'a.py':'x = 4\n'}]
        test=Mock(side_effect=[{'status':0},{'status':1,'output':FAILURE},{'status':1,'output':OTHER},{'status':0}])
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'awaiting_review');self.assertEqual(len(report['attempts']),3)
        self.assertEqual(report['decision']['action'],'review')
        prompt=self.draft.call_args_list[2].args[0]
        self.assertIn('expected 3 got 2',prompt);self.assertIn('expected 3 got 4',prompt)
        self.assertIn('earlier_attempts',prompt);self.assertIn('concrete observed failure',prompt)

    def test_same_import_failure_is_not_repeated_as_a_model_repair(self):
        test=Mock(return_value={'status':1,'output':IMPORT})
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'tests_failed');self.assertEqual(report['decision']['reason'],'unchanged_import_failure')
        self.assertEqual(test.call_count,2);self.draft.assert_called_once()

    def test_enhanced_reproduction_import_error_is_not_an_ordinary_failure(self):
        self.enhanced()
        def run(workspace):
            if workspace.read('test_grove_proposed_regression.py') is not None:
                return dict(status=1,output=IMPORT)
            return dict(status=0,output='synthetic',worker='same')
        report=self.run_experiment(Mock(side_effect=run))
        self.assertEqual(report['state'],'no_reproduction');self.assertIn('imports',report['decision']['guidance'])
        self.draft.assert_not_called();self.draft.review_candidate.assert_not_called()

    def test_enhanced_candidate_reproduction_fault_skips_review_and_model_penalty(self):
        self.enhanced()
        def run(workspace):
            if workspace.read('test_grove_proposed_regression.py') is not None:
                return dict(status=1,output=FAILURE) if workspace.read('a.py')=='x = 1\n' else dict(status=2,output=NO_TESTS)
            return dict(status=0,output='synthetic',worker='same')
        report=self.run_experiment(Mock(side_effect=run))
        self.assertEqual(report['state'],'no_tests');self.assertEqual(report['decision']['reason'],'reproduction_no_tests')
        self.draft.review_candidate.assert_not_called();self.assertEqual(Store(self.root).rows('model-measurement'),[])
        self.assertNotIn('candidate',report['benchmarks'])

    def test_enhanced_baseline_benchmark_fault_stops_before_more_samples_or_model(self):
        self.enhanced()
        test=Mock(side_effect=[{'status':0},{'status':125,'output':'docker: Error response from daemon'}])
        report=self.run_experiment(test)
        self.assertEqual(report['state'],'runner_error');self.assertEqual(report['decision']['reason'],'baseline_benchmark_runner_error')
        self.assertEqual(len(report['benchmarks']['baseline']['samples']),1);self.assertEqual(test.call_count,2)
        self.draft.propose_regression.assert_not_called();self.draft.assert_not_called()
        self.assertEqual(Store(self.root).rows('model-measurement'),[])

    def test_enhanced_candidate_benchmark_fault_skips_independent_review(self):
        self.enhanced()
        calls=0
        def run(workspace):
            nonlocal calls
            calls+=1
            if workspace.read('test_grove_proposed_regression.py') is not None:
                return dict(status=1,output=FAILURE) if workspace.read('a.py')=='x = 1\n' else dict(status=0)
            if calls==7:
                return dict(status=124,output='Test time limit reached',worker='same')
            return dict(status=0,worker='same')
        report=self.run_experiment(Mock(side_effect=run))
        self.assertEqual(report['state'],'runner_error');self.assertEqual(report['decision']['reason'],'candidate_benchmark_runner_timeout')
        self.assertEqual(len(report['benchmarks']['candidate']['samples']),1);self.draft.review_candidate.assert_not_called()
        self.assertEqual(Store(self.root).rows('model-measurement'),[])

    def test_prior_lessons_are_bounded_and_legacy_results_are_classified(self):
        task=self.plan['tasks'][0];identifier=task_id(task);digest=source_digest(self.source,task)
        row=dict(day='2026-12-22',task_id=identifier,source_digest=digest,state='tests_failed',baseline={'status':0},
                 candidate={'status':1,'output':FAILURE},attempts=[{'number':1,'result':{'status':1,'output':FAILURE}}],
                 implementation_plan={'changes':['x'*400],'verification':['y'*400],'limitations':['z'*400]})
        data=lessons([row],identifier)
        self.assertEqual(data[0]['decision']['candidate']['kind'],'assertion_failure')
        self.assertIn('expected 3 got 2',data[0]['test_output'])
        self.assertEqual(len(data[0]['implementation_plan']['changes'][0]),140)
        self.assertEqual(len(data[0]['attempts']),1);self.assertLess(len(prompt_json(data)),2400)
        self.assertEqual(select_task(self.source,[task],[dict(row,baseline={'status':125})],{})[0]['score'],
                         select_task(self.source,[task],[dict(row,baseline={'status':0})],{})[0]['score'])


if __name__=='__main__':unittest.main()
