"""Bounded autonomy policies and evidence; all model/runner calls are injected."""
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from autonomy_checkpoint import Checkpoint, fingerprint, resumable
from autonomy_control import update_control
from autonomy_evidence import environment_identity, evidence_summary, failure_signature, flakiness, public_fields, retention_preview, retry_runner, test_counts
from autonomy_policy import TaskBudget, acceptance, budget_preflight, diff_stats, estimate, model_task, prompt_telemetry, safety, scope, task_policy
from autonomy_runtime import BudgetExhausted
from autonomy_workflows import inspect, static_runner
from daily_improvement import experiment, validate_plan


class AutonomyPolicy(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'source';self.source.mkdir()
        (self.source/'app.py').write_text('x = 1\n')
        (self.source/'test_app.py').write_text('# immutable reference\n')
        (self.source/'test_hidden.py').write_text('# held-out secret\n')
        self.root=Path(self.tmp.name)/'state'
        self.plan={'tasks':[{'goal':'Improve the scoped application','targets':['app.py'],'references':['test_app.py']}]}
        self.now=datetime(2026,12,22,12,tzinfo=timezone.utc)

    def run_experiment(self, draft=None, test=None, plan=None, now=None):
        return experiment(self.source,self.root,plan or self.plan,draft or Mock(return_value={'app.py':'x = 2\n'}),
                          test or Mock(return_value={'status':0,'output':'Ran 2 tests\nOK'}),now=now or self.now)

    def run(self, *args, **kwargs):
        if (args and isinstance(args[0],unittest.TestResult)) or isinstance(kwargs.get('result'),unittest.TestResult):
            return super().run(*args,**kwargs)
        return self.run_experiment(*args,**kwargs)

    def pause(self):
        def draft(*args):
            update_control(self.root,paused=True)
            return {'app.py':'x = 2\n'}
        return self.run(draft=Mock(side_effect=draft))

    def test_explicit_resume_reuses_matching_stages_and_workspace(self):
        first=self.pause();self.assertEqual(first['state'],'paused')
        update_control(self.root,paused=False)
        draft=Mock(side_effect=AssertionError('completed draft must not be replayed'))
        test=Mock(return_value={'status':0,'output':'Ran 2 tests\nOK'})
        result=self.run(draft,test,dict(self.plan,_resume_experiment='latest'))
        self.assertEqual(result['state'],'awaiting_review');self.assertEqual(result['workspace'],first['workspace'])
        self.assertEqual(result['resume_count'],1);self.assertEqual(test.call_count,1);draft.assert_not_called()
        self.assertIn('baseline',result['checkpoint']['reused']);self.assertIn('draft',result['checkpoint']['reused'])
        self.assertEqual(stat.S_IMODE((Path(first['workspace']).parent/'checkpoint.json').stat().st_mode),0o600)

    def test_explicit_interrupted_resume_same_day_keeps_workspace_even_with_finished(self):
        first=self.pause();update_control(self.root,paused=False)
        first['state']='interrupted';first['recovered_at']=self.now.isoformat()
        from cluster_setup import private_json
        private_json(self.root/'latest.json',first)
        private_json(Path(first['workspace']).parent/'report.json',first)
        draft=Mock(side_effect=AssertionError('completed draft must not be replayed'))
        test=Mock(return_value={'status':0,'output':'Ran 2 tests\nOK'})
        result=self.run(draft,test,dict(self.plan,_resume_experiment='latest'))
        self.assertEqual(result['state'],'awaiting_review');self.assertEqual(result['workspace'],first['workspace'])
        self.assertEqual(result['resume_count'],1);self.assertEqual(test.call_count,1);draft.assert_not_called()
        self.assertIn('finished',result);self.assertNotIn('error',result)

    def test_explicit_older_checkpoint_is_used_despite_latest_terminal_report(self):
        first=self.pause();update_control(self.root,paused=False)
        from cluster_setup import private_json
        latest='2026-12-22-'+'d'*12
        folder=self.root/latest;folder.mkdir(parents=True)
        newer=dict(experiment_id=latest,day='2026-12-22',state='no_change')
        private_json(folder/'report.json',newer);private_json(self.root/'latest.json',newer)
        result=self.run(plan=dict(self.plan,_resume_experiment=first['experiment_id']))
        self.assertEqual(result['state'],'awaiting_review');self.assertEqual(result['experiment_id'],first['experiment_id'])
        self.assertEqual(json.loads((folder/'report.json').read_text())['state'],'no_change')

    def test_manual_resume_can_continue_an_idle_checkpoint_for_the_same_configured_scope(self):
        from autonomy_settings import defaults, goal_plan
        scoped=goal_plan(self.plan,defaults(self.plan))
        def draft(*args):
            update_control(self.root,paused=True)
            return {'app.py':'x = 2\n'}
        first=self.run(draft=Mock(side_effect=draft),plan=scoped)
        self.assertEqual(first['state'],'paused');self.assertEqual(first['owner_goal'],'goal-1')
        update_control(self.root,paused=False)
        result=self.run(plan=dict(self.plan,_resume_experiment='latest'))
        self.assertEqual(result['state'],'awaiting_review');self.assertEqual(result['workspace'],first['workspace'])
        self.assertEqual(result['resume_count'],1)

    def test_source_or_runner_mismatch_refuses_explicit_resume(self):
        self.pause();update_control(self.root,paused=False)
        (self.source/'app.py').write_text('x = 9\n')
        with self.assertRaisesRegex(ValueError,'No safe resumable checkpoint'):
            self.run(plan=dict(self.plan,_resume_experiment='latest'))
        (self.source/'app.py').write_text('x = 1\n')
        with patch.dict(os.environ,{'GROVE_CODE_TEST_IMAGE':'different-image'}):
            with self.assertRaisesRegex(ValueError,'No safe resumable checkpoint'):
                self.run(plan=dict(self.plan,_resume_experiment='latest'))

    def test_changed_owner_direction_invalidates_only_candidate_stages(self):
        first=self.pause();update_control(self.root,paused=False,instruction='Focus on exact arithmetic')
        draft=Mock(return_value={'app.py':'x = 3\n'})
        test=Mock(return_value={'status':0})
        result=self.run(draft,test,dict(self.plan,_resume_experiment=first['experiment_id']))
        self.assertEqual(result['state'],'awaiting_review');draft.assert_called_once();self.assertEqual(test.call_count,1)
        self.assertIn('Focus on exact arithmetic',draft.call_args.args[0]);self.assertIn('baseline',result['checkpoint']['reused'])
        self.assertNotIn('draft',result['checkpoint']['reused']);self.assertEqual((Path(result['workspace'])/'app.py').read_text(),'x = 3\n')

    def test_checkpoint_does_not_replay_unknown_inflight_operation(self):
        folder=self.root/('2026-12-22-'+'a'*12);folder.mkdir(parents=True)
        journal=Checkpoint(folder,folder.name,fingerprint(self.source,self.plan['tasks'][0],self.plan))
        with self.assertRaisesRegex(RuntimeError,'uncertain'):
            journal.run('draft',lambda:(_ for _ in ()).throw(RuntimeError('uncertain')),kind='model_stages')
        self.assertEqual(journal.data['inflight']['stage'],'draft')
        with self.assertRaisesRegex(ValueError,'external model operation'):
            journal.run('draft',lambda:{},kind='model_stages')
        from cluster_setup import private_json
        private_json(folder/'report.json',dict(state='paused',experiment_id=folder.name,task_id='unknown'))
        private_json(self.root/'latest.json',dict(state='paused',experiment_id=folder.name))
        self.assertIsNone(resumable(self.root,self.source,self.plan['tasks'],self.plan))

    def test_heldout_names_contents_and_evidence_are_not_model_context(self):
        task=dict(self.plan['tasks'][0],heldout=['test_hidden.py'],goal='Improve app; never inspect test_hidden.py',
                  acceptance_checks=[{'id':'hidden','evidence':'heldout','expected':'passed'}])
        plan={'tasks':[task]};draft=Mock(return_value={'app.py':'x = 2\n'})
        def test(workspace):
            if 'heldout' in workspace.root.name:
                self.assertEqual(workspace.read('test_hidden.py'),'# held-out secret\n')
                return {'status':1 if workspace.read('app.py')=='x = 2\n' else 0,'output':'FAIL: hidden suite' if workspace.read('app.py')=='x = 2\n' else 'Ran 1 test\nOK'}
            self.assertIsNone(workspace.read('test_hidden.py'))
            return {'status':0,'output':'Ran 2 tests\nOK'}
        report=self.run(draft,test,plan)
        self.assertEqual(report['state'],'heldout_failed');self.assertEqual(report['heldout']['state'],'failed')
        self.assertNotIn('test_hidden.py',draft.call_args.args[0]);self.assertNotIn('held-out secret',draft.call_args.args[0])
        self.assertNotIn('test_hidden.py',draft.call_args.args[2]);self.assertNotIn('heldout',model_task(task))
        self.assertNotIn('acceptance_checks',model_task(task));self.assertNotIn('heldout_evidence',public_fields(report))
        self.assertNotIn('held-out secret',json.dumps(public_fields(report)))

    def test_heldout_overlap_and_static_mode_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'separate'):
            validate_plan({'tasks':[dict(self.plan['tasks'][0],heldout=['test_app.py'])]})
        with self.assertRaisesRegex(ValueError,'isolated mode'):
            validate_plan({'tasks':[dict(self.plan['tasks'][0],task_type='documentation',targets=['README.md'],heldout=['test_hidden.py'])]})

    def test_baseline_flakiness_stops_before_model(self):
        plan=dict(self.plan,evidence_workflow=True,benchmark_repetitions=2)
        draft=Mock();test=Mock(side_effect=[{'status':0},{'status':1,'output':'FAIL: test_case\nAssertionError: x'},{'status':0}])
        report=self.run(draft,test,plan)
        self.assertEqual(report['state'],'flaky_tests');self.assertEqual(report['flakiness']['baseline']['state'],'flaky')
        draft.assert_not_called();self.assertEqual(test.call_count,3)

    def test_candidate_flakiness_is_explicit_and_not_a_model_failure(self):
        plan=dict(self.plan,evidence_workflow=True,benchmark_repetitions=2)
        draft=Mock(return_value={'app.py':'x = 2\n'})
        draft.propose_regression.return_value={'test':'import unittest\n','rationale':'observed','expected_failure':'failure'}
        calls={'baseline':0,'candidate':0}
        def test(workspace):
            if workspace.root.name=='reproduction-baseline':return {'status':1,'output':'FAIL: reproduction\nAssertionError: x'}
            if workspace.root.name=='reproduction-candidate':return {'status':0}
            phase='baseline' if workspace.read('app.py')=='x = 1\n' else 'candidate'
            calls[phase]+=1
            if phase=='candidate' and calls[phase]==2:return {'status':1,'output':'FAIL: mixed\nAssertionError: x'}
            return {'status':0}
        report=self.run(draft,test,plan)
        self.assertEqual(report['state'],'flaky_tests');self.assertEqual(report['flakiness']['candidate']['state'],'flaky')
        draft.review_candidate.assert_not_called();self.assertEqual(calls,{'baseline':3,'candidate':3})

    def test_flakiness_distinguishes_setup_faults_and_infrastructure(self):
        self.assertEqual(flakiness([{'status':0},{'status':1,'output':'FAIL: case\nAssertionError: x'}])['state'],'flaky')
        self.assertEqual(flakiness([{'status':0},{'status':1,'signal':{'kind':'dependency_or_import'}}])['state'],'mixed_nonordinary')
        self.assertEqual(flakiness([{'status':0},{'status':125}])['state'],'unavailable')
        self.assertEqual(flakiness([{'status':0}])['state'],'insufficient')

    def test_static_documentation_checks_links_without_docker(self):
        (self.source/'README.md').write_text('[Guide](guide.md)\n');(self.source/'guide.md').write_text('Guide\n')
        plan={'tasks':[{'goal':'Fix documentation','task_type':'documentation','targets':['README.md'],'references':['guide.md']}]}
        test=Mock(side_effect=AssertionError('static workflows must not invoke Docker'))
        report=self.run(Mock(return_value={'README.md':'[Guide](guide.md)\nUpdated.\n'}),test,plan)
        self.assertEqual(report['state'],'awaiting_review');self.assertEqual(report['workflow_checks']['issues'],[]);test.assert_not_called()
        self.assertEqual(report['test_mode'],'static')

    def test_static_dependency_audit_records_additions_and_removals(self):
        (self.source/'requirements.txt').write_text('old==1\n')
        plan={'tasks':[{'goal':'Audit dependencies','task_type':'dependency_audit','targets':['requirements.txt']}]}
        test=Mock(side_effect=AssertionError('no dependency installation'))
        report=self.run(Mock(return_value={'requirements.txt':'new==2\n'}),test,plan)
        self.assertEqual(report['state'],'awaiting_review');self.assertEqual(report['workflow_checks']['changes'],[
            {'path':'requirements.txt','kind':'declared','added':['new'],'removed':['old']}]);test.assert_not_called()

    def test_research_requires_exact_local_citation_and_quote(self):
        (self.source/'source.txt').write_text('Exact owner fact.\n');(self.source/'notes.md').write_text('# Notes\n')
        plan={'tasks':[{'goal':'Summarize owner evidence','task_type':'research','targets':['notes.md'],'references':['source.txt']}]}
        test=Mock(side_effect=AssertionError('no network'))
        report=self.run(Mock(return_value={'notes.md':'source.txt: "Exact owner fact."\n'}),test,plan)
        self.assertEqual(report['state'],'awaiting_review');self.assertEqual(report['workflow_checks']['checks'][0]['quoted_references'],['source.txt']);test.assert_not_called()
        report=self.run(Mock(return_value={'notes.md':'source.txt: "unsupported claim"\n'}),test,dict(plan,_fresh=True))
        self.assertEqual(report['state'],'acceptance_failed')

    def test_task_limits_stop_before_an_additional_test(self):
        task=dict(self.plan['tasks'][0],limits={'test_runs':1})
        test=Mock(return_value={'status':0})
        report=self.run(test=test,plan={'tasks':[task]})
        self.assertEqual(report['state'],'budget_exhausted');self.assertEqual(test.call_count,1)
        self.assertEqual(report['task_budget']['counts']['test_runs'],1)

    def test_task_budget_counts_actual_model_calls_and_elapsed_time(self):
        budget=TaskBudget({'limits':{'model_calls':1,'seconds':10}}, {})
        budget.check('model_calls')
        with self.assertRaisesRegex(BudgetExhausted,'model calls'):budget.check('model_calls')
        budget=TaskBudget({'limits':{'seconds':1}}, {},elapsed=2)
        with self.assertRaisesRegex(BudgetExhausted,'elapsed'):budget.check(None)

    def test_diff_limit_and_risky_calls_require_owner_review_before_apply(self):
        task=dict(self.plan['tasks'][0],max_diff_lines=1)
        report=self.run(draft=Mock(return_value={'app.py':'x = 2\ny = 3\n'}),plan={'tasks':[task]})
        self.assertEqual(report['state'],'needs_permission');self.assertEqual((Path(report['workspace'])/'app.py').read_text(),'x = 1\n')
        self.assertEqual(diff_stats({'a.py':'x=1\n'},{'a.py':'x=2\ny=3\n'})['total'],3)
        report=self.run(draft=Mock(return_value={'app.py':'import os\nos.system("no")\n'}),plan=dict(self.plan,_fresh=True))
        self.assertEqual(report['state'],'needs_permission');self.assertTrue(report['safety']['requires_owner_permission'])
        self.assertEqual(safety({'a.py':'x=1'},{'a.py':'import os\nos.system("x")'})['findings'][0]['symbol'],'os.system')

    def test_acceptance_checks_are_owner_only_and_fail_closed(self):
        task=dict(self.plan['tasks'][0],acceptance_checks=[{'id':'candidate','evidence':'candidate','expected':'failed'}])
        report=self.run(plan={'tasks':[task]})
        self.assertEqual(report['state'],'acceptance_failed');self.assertEqual(report['acceptance_checks'][0]['state'],'unmet')
        self.assertEqual(acceptance(task,{'candidate':{'status':1,'output':'FAIL: case'}})[0]['state'],'met')

    def test_reference_integrity_detects_workspace_mutation(self):
        def test(workspace):
            if workspace.read('app.py')=='x = 2\n':(workspace.root/'test_app.py').write_text('changed\n')
            return {'status':0}
        report=self.run(test=test)
        self.assertEqual(report['state'],'reference_conflict');self.assertEqual(report['reference_integrity']['changed'],['test_app.py'])

    def test_failure_signatures_ignore_paths_line_numbers_and_addresses(self):
        first=failure_signature('assertion_failure',['/tmp/a/test.py line 12: AssertionError 0x123'])
        second=failure_signature('assertion_failure',['/other/b/test.py line 99: AssertionError 0xabc'])
        self.assertEqual(first,second)

    def test_retry_only_explicit_transient_runner_completion(self):
        transient={'status':125,'output':'Cannot connect to the Docker daemon','retryable':True}
        test=Mock(side_effect=[transient,{'status':0}]);sleep=Mock()
        result=retry_runner(test,None,sleep=sleep);self.assertEqual(result['retry_count'],1);sleep.assert_called_once_with(0.25)
        test=Mock(side_effect=[{'status':1,'output':'FAIL: ordinary','retryable':True},{'status':0}]);sleep=Mock()
        self.assertEqual(retry_runner(test,None,sleep=sleep)['status'],1);self.assertEqual(test.call_count,1);sleep.assert_not_called()
        test=Mock(side_effect=[dict(transient,state='unknown'),{'status':0}]);sleep=Mock()
        self.assertEqual(retry_runner(test,None,sleep=sleep)['status'],125);self.assertEqual(test.call_count,1);sleep.assert_not_called()

    def test_counts_prompt_telemetry_and_scope_are_bounded(self):
        self.assertEqual(test_counts('Ran 3 tests\nFAILED (failures=1, errors=2, skipped=1)',2),
                         {'discovered':3,'failures':1,'errors':2,'skipped':1,'retry_count':2})
        report={}
        for index in range(15):prompt_telemetry(report,str(index),'x'*9000,'x'*8000)
        self.assertEqual(len(report['prompt_telemetry']),12);self.assertTrue(report['prompt_telemetry'][0]['truncated'])
        result=scope(self.source,dict(self.plan['tasks'][0],heldout=['test_hidden.py']))
        self.assertTrue(result['ready']);self.assertEqual(result['heldout'][0]['state'],'present')
        self.assertFalse(scope(self.source,dict(self.plan['tasks'][0],references=['missing.py']))['ready'])

    def test_global_budget_preflight_is_read_only_and_blocks_when_enabled(self):
        from autonomy_store import Store
        plan=dict(self.plan,budgets={'model_calls':1,'runtime_seconds':100},preflight_budgets=True)
        Store(self.root).put('budget',self.now.date().isoformat(),{'model_calls':1})
        self.assertTrue(budget_preflight(self.root,self.plan['tasks'][0],plan,self.now)['blocked'])
        test=Mock();draft=Mock();report=self.run(draft,test,plan)
        self.assertEqual(report['state'],'budget_exhausted');draft.assert_not_called();test.assert_not_called()
        self.assertEqual(estimate(self.plan['tasks'][0],self.plan)['model_calls'],2)

    def test_resume_preflight_counts_remaining_not_completed_or_extra_repairs(self):
        from autonomy_policy import remaining_estimate
        plan=dict(self.plan,evidence_workflow=True)
        initial=estimate(self.plan['tasks'][0],plan)
        remaining=remaining_estimate(self.plan['tasks'][0],plan,('baseline','regression-proposal','draft','repair-2'))
        self.assertEqual(remaining['model_calls'],1);self.assertEqual(remaining['model_stages'],1)
        self.assertEqual(remaining['test_runs'],initial['test_runs']-1)
        self.assertEqual(remaining_estimate(self.plan['tasks'][0],plan,('candidate-1','candidate-2'))['test_runs'],initial['test_runs']-1)

    def test_cooldown_blocks_unchanged_failed_task_only(self):
        from improvement_planner import select_task, source_digest, task_id
        task=self.plan['tasks'][0]
        history=[dict(task_id=task_id(task),source_digest=source_digest(self.source,task),state='tests_failed',day='2026-12-22',finished=self.now.isoformat())]
        chosen,backlog=select_task(self.source,[task],history,{},cooldown=60,now=self.now+timedelta(seconds=10))
        self.assertIsNone(chosen);self.assertEqual(backlog[0]['blocked'],'cooldown')
        chosen,_=select_task(self.source,[task],history,{},cooldown=60,now=self.now+timedelta(seconds=61))
        self.assertIsNotNone(chosen)

    def test_retention_preview_never_deletes_and_protects_latest(self):
        from cluster_setup import private_json
        old='2020-01-01-'+'a'*12;latest='2026-12-22-'+'b'*12
        for identifier in (old,latest):
            folder=self.root/identifier;folder.mkdir(parents=True)
            private_json(folder/'report.json',dict(day=identifier[:10],state='tests_failed',finished=identifier[:10]+'T00:00:00Z'))
        private_json(self.root/'latest.json',dict(experiment_id=latest))
        data=retention_preview(self.root,30)
        self.assertEqual([row['experiment_id'] for row in data['candidates']],[old]);self.assertTrue((self.root/old).exists())

    def test_evidence_summary_and_activity_exclude_raw_heldout(self):
        from activity_view import snapshot
        from cluster_setup import private_json
        identifier='2026-12-22-'+'c'*12;folder=self.root/identifier;folder.mkdir(parents=True)
        report=dict(experiment_id=identifier,day='2026-12-22',state='heldout_failed',heldout={'state':'failed','paths':['test_hidden.py']},
                    heldout_evidence={'candidate':{'output':'private held-out output'}},checkpoint={'schema':1,'resumable':False,'completed':['baseline'],'secret':'omit'})
        private_json(folder/'report.json',report);private_json(self.root/'latest.json',report)
        summary=evidence_summary(self.root,identifier);self.assertNotIn('heldout_evidence',summary);self.assertNotIn('secret',summary['checkpoint'])
        state=self.root.parent/'dashboard';(state/'improvement').mkdir(parents=True)
        private_json(state/'improvement'/'latest.json',report)
        data=snapshot(state);self.assertEqual(data['heldout']['state'],'failed');self.assertNotIn('private held-out output',json.dumps(data))

    def test_offline_doctor_reports_static_workflow_and_explicit_model(self):
        from autonomy_diagnostics import doctor
        (self.source/'README.md').write_text('# README\n');(self.source/'settings.json').write_text(json.dumps({'models':{'Owner model':'ollama:custom'}}))
        config=self.source/'improvement.json';config.write_text(json.dumps({'model':'Owner model','tasks':[{'goal':'Improve docs','task_type':'documentation','targets':['README.md']}]}))
        with patch('code_runner.available',return_value=(False,'Docker unavailable')):
            result=doctor(self.source,config,self.root)
        self.assertTrue(result['ready']);self.assertEqual(result['tasks'][0]['model'],'Owner model');self.assertFalse(result['runner']['available'])

    def test_environment_identity_ignores_unknown_fields(self):
        self.assertEqual(environment_identity({'worker':'one','environment':{'image_id':'sha256:abc','private':'omit'}}),{'worker':'one','image_id':'sha256:abc'})


if __name__ == '__main__':
    unittest.main()
