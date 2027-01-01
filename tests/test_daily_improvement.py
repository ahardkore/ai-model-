"""Development loop tests with fake model/runner; never execute candidate code."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from daily_improvement import experiment, locked, install_timer, validate_plan
from test_improvement_numeric import ArithmeticBaseline


class DailyImprovement(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source=Path(self.temp.name)/'source'
        self.source.mkdir()
        (self.source/'module.py').write_text('x = 1\n')
        self.root=Path(self.temp.name)/'experiments'
        self.plan={'tasks':[{'goal':'Improve a numeric edge case','targets':['module.py'],'references':[]}]}
        self.now=datetime(2026,12,22,tzinfo=timezone.utc)
        self.draft=Mock(return_value={'module.py':'x = 2\n'})
        self.test=Mock(return_value={'status':0,'output':'synthetic test result'})

    def run_experiment(self, **kwargs):
        return experiment(self.source,self.root,self.plan,self.draft,self.test,now=kwargs.get('now',self.now))

    def test_candidate_is_applied_only_to_development_copy(self):
        report=self.run_experiment()
        self.assertEqual(report['state'],'awaiting_review')
        self.assertEqual((self.source/'module.py').read_text(),'x = 1\n')
        self.assertEqual((Path(report['workspace'])/'module.py').read_text(),'x = 2\n')
        self.assertIn('+x = 2',Path(report['diff']).read_text())
        self.assertEqual(self.test.call_count,2)
        self.assertFalse(report['source_changed_during_run'])
        self.assertEqual(json.loads((self.root/'latest.json').read_text()),report)

    def test_once_per_day_and_fresh_source_next_day(self):
        first=self.run_experiment()
        self.assertEqual(self.run_experiment(),first)
        self.assertEqual(self.draft.call_count,1)
        second=self.run_experiment(now=self.now+timedelta(days=1))
        self.assertNotEqual(first['workspace'],second['workspace'])
        self.assertEqual(self.draft.call_args.args[1],{'module.py':'x = 1\n'})

    def test_interrupted_report_from_previous_day_is_recovered_without_reusing_its_workspace(self):
        from cluster_setup import private_json
        folder=self.root/('2026-12-21-'+'a'*12)
        folder.mkdir(parents=True)
        report=dict(day='2026-12-21',experiment_id=folder.name,state='running',workspace=str(folder/'workspace'))
        private_json(folder/'report.json',report);private_json(self.root/'latest.json',report)
        result=self.run_experiment()
        self.assertEqual(result['state'],'awaiting_review')
        recovered=json.loads((folder/'report.json').read_text())
        self.assertEqual(recovered['state'],'interrupted')
        self.assertIn('recovered_at',recovered)
        self.assertNotEqual(result['workspace'],report['workspace'])

    def test_source_conflict_is_not_awaiting_review_without_enhanced_evidence(self):
        def draft(*args):
            (self.source/'module.py').write_text('external edit\n')
            return {'module.py':'x = 2\n'}
        self.draft.side_effect=draft
        result=self.run_experiment()
        self.assertEqual(result['state'],'source_conflict')
        self.assertTrue(result['source_changed_during_run'])
        self.assertEqual((self.source/'module.py').read_text(),'external edit\n')

    def test_failures_are_reported_not_deployed(self):
        self.test.side_effect=[{'status':0},{'status':1,'output':'failed'}]
        report=self.run_experiment()
        self.assertEqual(report['state'],'tests_failed')
        self.assertEqual((self.source/'module.py').read_text(),'x = 1\n')

    def test_model_error_is_durable(self):
        self.draft.side_effect=ValueError('no model response')
        report=self.run_experiment()
        self.assertEqual(report['state'],'error')
        self.assertIn('no model response',report['error'])
        self.assertEqual(json.loads((self.root/'latest.json').read_text())['state'],'error')

    def test_unchanged_response_is_not_an_improvement_claim(self):
        self.draft.return_value={'module.py':'x = 1\n'}
        report=self.run_experiment()
        self.assertEqual(report['state'],'no_change')
        self.assertEqual(self.test.call_count,1)

    def test_invalid_python_is_not_applied(self):
        self.draft.return_value={'module.py':'return 1'}
        report=self.run_experiment()
        self.assertEqual(report['state'],'error')
        self.assertEqual((Path(report['workspace'])/'module.py').read_text(),'x = 1\n')

    def test_extra_targets_not_applied(self):
        self.draft.return_value={'module.py':'x = 2','extra.py':'print(1)'}
        report=self.run_experiment()
        self.assertEqual(report['state'],'error')
        self.assertFalse((Path(report['workspace'])/'extra.py').exists())

    def test_overlapping_runs_do_not_duplicate_work(self):
        with locked(self.root):
            with self.assertRaisesRegex(ValueError,'already running'):
                self.run_experiment()
        self.draft.assert_not_called()

    def test_path_validation(self):
        for name in ('../live.py','/tmp/live.py','.git/config'):
            with self.assertRaises(ValueError):
                validate_plan({'tasks':[{'goal':'test','targets':[name]}]})
        with self.assertRaises(ValueError):
            experiment(self.source,self.source,self.plan,self.draft,self.test)

    def test_routing_plan_rejects_duplicate_models_and_tasks_before_launch(self):
        for models in ([{'name':'same'},{'name':'same'}], [{'name':'x','tasks':['coding','coding']}], [{'name':'x','tasks':['']} ]):
            with self.subTest(models=models), self.assertRaises(ValueError):
                validate_plan(dict(self.plan,routing_models=models))

    def test_runner_preflight_checks_local_image_without_downloading(self):
        from autonomy_runtime import RunnerSetupError
        from daily_improvement import runner_admission
        image='sha256:'+'a'*64
        with patch('code_runner.available',return_value=(True,'trusted')), patch('code_runner.pin_image',return_value=image) as pin:
            self.assertEqual(runner_admission(self.plan,self.source),image)
            pin.assert_called_once()
        with patch('code_runner.available',return_value=(False,'Docker unavailable')), patch('code_runner.pin_image') as pin:
            with self.assertRaisesRegex(RunnerSetupError,'Docker unavailable'):runner_admission(self.plan,self.source)
            pin.assert_not_called()

    def test_remote_test_runner_only_validates_explicit_local_inventory(self):
        from autonomy_runtime import RunnerSetupError
        from daily_improvement import runner_admission
        plan=dict(self.plan,cluster={'inventory':'cluster.json','tests':True})
        with patch('cluster_client.load_inventory',return_value=[{'id':'worker'}]) as load, \
             patch('code_runner.available',side_effect=AssertionError('must not use local Docker')):
            self.assertIsNone(runner_admission(plan,self.source))
            load.assert_called_once_with(self.source/'cluster.json')
        with patch('cluster_client.load_inventory',side_effect=ValueError('invalid')):
            with self.assertRaisesRegex(RunnerSetupError,'inventory'):runner_admission(plan,self.source)

    def test_model_admission_skips_ineligible_tasks_before_creating_evidence(self):
        (self.source/'other.py').write_text('y = 1\n')
        self.plan['tasks']=[dict(goal='Unsupported',targets=['module.py'],task_kind='coding'),
                            dict(goal='Supported',targets=['other.py'],task_kind='research')]
        self.draft.return_value={'other.py':'y = 2\n'}
        def choose(task):
            if task['task_kind']=='coding':raise ValueError('No model for coding')
            return 'specialist'
        report=experiment(self.source,self.root,self.plan,self.draft,self.test,now=self.now,model_for_task=choose)
        self.assertEqual(report['state'],'awaiting_review')
        self.assertEqual(report['goal'],'Supported')
        self.assertEqual(report['changed'],['other.py'])
        self.assertEqual((self.source/'other.py').read_text(),'y = 1\n')

    def test_model_admission_checks_known_review_and_fixed_limits_without_network(self):
        from autonomy_runtime import ModelSetupError
        from chat_model_setup import GIB
        from daily_improvement import model_admission
        configured={'tiny':'ollama:qwen2.5:0.5b','q7':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b',
                    'q14':'ollama:huihui_ai/qwen2.5-coder-abliterate:14b','custom':'ollama:custom'}
        (self.source/'settings.json').write_text(json.dumps({'models':configured,'ollama_context':32768}))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}) as host:
            _,choose,memory=model_admission(self.source,self.root,dict(self.plan,model='q7'),self.root)
            self.assertEqual(memory,8*GIB);self.assertEqual(choose(self.plan['tasks'][0]),'q7')
            host.assert_called_once()
            with self.assertRaisesRegex(ModelSetupError,'available RAM'):
                model_admission(self.source,self.root,dict(self.plan,model='q14'),self.root)[1](self.plan['tasks'][0])
            with self.assertRaisesRegex(ModelSetupError,'review_model:.*not suitable'):
                model_admission(self.source,self.root,dict(self.plan,model='q7',review_model='tiny'),self.root)
            with self.assertRaisesRegex(ModelSetupError,'review_model:.*available RAM'):
                model_admission(self.source,self.root,dict(self.plan,model='q7',review_model='q14'),self.root)
            self.assertEqual(model_admission(self.source,self.root,dict(self.plan,model='q7',review_model='q14',review_model_min_memory_bytes=GIB),self.root)[1](self.plan['tasks'][0]),'q7')
            with patch('improvement_planner.host_profile',side_effect=AssertionError('remote model must not use local RAM')):
                _,choose,_=model_admission(self.source,self.root,dict(self.plan,cluster={'model':'remote'},model='q14'),self.root)
                self.assertEqual(choose(self.plan['tasks'][0]),'Cluster coding')
        (self.source/'settings.json').write_text(json.dumps({'models':configured,'ollama_context':32769}))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}):
            with self.assertRaisesRegex(ModelSetupError,'context limit'):
                model_admission(self.source,self.root,dict(self.plan,model='q7'),self.root)[1](self.plan['tasks'][0])

    def test_plan_reports_unsuitable_models_without_starting_a_runtime(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from chat_model_setup import GIB
        from daily_improvement import main
        plan=dict(self.plan,model='tiny')
        (self.source/'improvement.json').write_text(json.dumps(plan))
        (self.source/'settings.json').write_text(json.dumps({'models':{'tiny':'ollama:qwen2.5:0.5b'}}))
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}), \
             patch('daily_improvement.runner_admission',side_effect=AssertionError('no runner')), \
             patch('sys.argv',['daily_improvement.py','--plan','--config',str(self.source/'improvement.json'),'--state',str(self.root)]), redirect_stdout(output):
            main()
        report=json.loads(output.getvalue())
        self.assertIsNone(report['selected']);self.assertIn('not suitable',report['model_error'])
        self.assertEqual(report['backlog'][0]['blocked'],'needs_model_setup')
        self.assertFalse(report['model_profiles']['tiny']['autonomy_coding'])
        self.assertFalse(self.root.exists())

    def test_plan_exposes_the_explicit_eligible_model(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from chat_model_setup import GIB
        from daily_improvement import main
        (self.source/'improvement.json').write_text(json.dumps(dict(self.plan,model='q7')))
        (self.source/'settings.json').write_text(json.dumps({'models':{'q7':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b'}}))
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}), \
             patch('daily_improvement.runner_admission',side_effect=AssertionError('no runner')), \
             patch('sys.argv',['daily_improvement.py','--plan','--config',str(self.source/'improvement.json'),'--state',str(self.root)]), redirect_stdout(output):
            main()
        report=json.loads(output.getvalue())
        self.assertEqual(report['model'],'q7');self.assertIsNotNone(report['selected'])
        self.assertEqual(report['backlog'][0]['task_kind'],'coding')
        self.assertEqual(report['model_profiles']['q7']['coding'],'specialized')
        self.assertNotIn('model_error',report);self.assertFalse(self.root.exists())

    def test_plan_without_model_explains_explicit_setup(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from daily_improvement import main
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), \
             patch('sys.argv',['daily_improvement.py','--plan','--config',str(self.source/'improvement.json'),'--state',str(self.root)]), redirect_stdout(output):
            main()
        report=json.loads(output.getvalue())
        self.assertIsNone(report['selected']);self.assertIn('settings.json',report['model_error'])
        self.assertEqual(report['backlog'][0]['blocked'],'needs_model_setup')

    def test_selected_model_and_known_profile_are_recorded(self):
        self.draft.model='specialist'
        self.draft.model_profile={'coding':'specialized','min_memory_bytes':8589934592,'context_tokens':32768,'autonomy_coding':True}
        report=experiment(self.source,self.root,self.plan,self.draft,self.test,now=self.now,model_for_task=lambda task:'specialist')
        self.assertEqual(report['state'],'awaiting_review')
        self.assertEqual(report['model'],'specialist');self.assertEqual(report['model_profile'],self.draft.model_profile)
        self.assertEqual(json.loads((self.root/'latest.json').read_text())['model_profile'],self.draft.model_profile)

    def test_idle_cli_reports_empty_goals_without_model_or_runner_setup(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from autonomy_settings import defaults, save
        from daily_improvement import main
        import os
        data=self.root/'data';state=data/'improvement'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        settings=defaults(self.plan);settings['goals'][0]['enabled']=False
        save(data,settings,self.plan)
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), patch('daily_improvement.model_admission',side_effect=AssertionError('must not call')), \
             patch('sys.argv',['daily_improvement.py','--idle','--state',str(state)]), patch.dict(os.environ), redirect_stdout(output):
            main()
        self.assertEqual(json.loads(output.getvalue())['state'],'no_eligible_goals')

    def test_idle_cli_initializes_missing_policy_for_checkpoints_and_reports_invalid_policy(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from daily_improvement import main
        from idle_autonomy import idle_checkpoint, note_activity
        import os
        data=self.root/'data';state=data/'improvement'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), \
             patch('sys.argv',['daily_improvement.py','--idle','--plan','--state',str(state)]), \
             patch.dict(os.environ), redirect_stdout(output):
            main()
            self.assertTrue((data/'autonomy-settings.json').exists())
            note_activity(data,100)
            with patch('idle_autonomy.time.time',return_value=401):
                idle_checkpoint(state)
        self.assertEqual(len(json.loads(output.getvalue())['backlog']),1)
        (data/'autonomy-settings.json').write_text('invalid')
        output=StringIO()
        with patch('daily_improvement.HERE',self.source), \
             patch('sys.argv',['daily_improvement.py','--idle','--plan','--state',str(state)]), \
             patch.dict(os.environ), redirect_stdout(output), self.assertRaises(SystemExit) as caught:
            main()
        self.assertEqual(caught.exception.code,1)
        self.assertEqual(json.loads(output.getvalue())['state'],'configuration_error')

    def test_cli_routing_only_accepts_a_non_coding_task_model_before_runner_setup(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from daily_improvement import main
        plan=dict(model=None,routing_models=[{'name':'specialist','tasks':['research']}],
                  tasks=[dict(goal='Research scope',targets=['module.py'],task_kind='research')])
        (self.source/'improvement.json').write_text(json.dumps(plan))
        (self.source/'settings.json').write_text(json.dumps({'models':{'specialist':'ollama:specialist'}}))
        class FakeAssistant:
            def __init__(self,cfg,db):self.cfg=cfg
            def release_engine(self):pass
            def _code_completion(self,*args,**kwargs):return ''
        output=StringIO();draft=Mock();run=Mock(return_value={'state':'no_change'})
        with patch('daily_improvement.HERE',self.source), patch('daily_improvement.os.chdir'), \
             patch('sys.argv',['daily_improvement.py','--state',str(self.root)]), redirect_stdout(output), \
             patch('cpu_policy.configure_cpu_threads'), patch('cpu_policy.lower_background_priority'), \
             patch('code_runner.available',return_value=(True,'ready')), patch('code_runner.pin_image',return_value='sha256:'+'a'*64), \
             patch('assistant.Assistant',FakeAssistant), patch('coding_strategy.PlanningDrafter',return_value=draft) as make_draft, \
             patch('daily_improvement.experiment',run), patch('grove_ollama.stop'):
            main()
        self.assertEqual(make_draft.call_args.args[1],'specialist')
        self.assertEqual(run.call_args.kwargs['model_for_task'](plan['tasks'][0]),'specialist')
        self.assertEqual(json.loads(output.getvalue())['state'],'no_change')

    def test_timer_installer_enables_daily_user_timer_only(self):
        with patch('daily_improvement.Path.home',return_value=Path(self.temp.name)),patch('daily_improvement.subprocess.run') as run:
            install_timer(self.source/'improvement.json',self.root)
        units=Path(self.temp.name)/'.config/systemd/user'
        service=(units/'grove-improvement.service').read_text()
        timer=(units/'grove-improvement.timer').read_text()
        self.assertIn('00:00:00 UTC',timer)
        self.assertIn('Persistent=true',timer)
        self.assertIn('TimeoutStartSec=45min',service)
        self.assertNotIn('git push',service)
        self.assertEqual(run.call_args.args[0],['systemctl','--user','enable','--now','grove-improvement.timer'])

    def test_tactic_plan_options_validated(self):
        with self.assertRaises(ValueError):validate_plan(dict(self.plan,adaptive_tactics='yes'))
        with self.assertRaises(ValueError):validate_plan(dict(self.plan,autotune='yes'))
        validate_plan(dict(self.plan,autotune=False))
        with self.assertRaises(ValueError):validate_plan(dict(self.plan,model_alternatives=[]))
        with self.assertRaises(ValueError):validate_plan(dict(self.plan,model_alternatives=['a-model','a-model']))
        validate_plan(dict(self.plan,model_alternatives=['a-model'],handoff=True,tool_growth=False,adaptive_tactics=True))

    def test_tactic_switches_repair_model_on_later_attempt(self):
        switched=[]
        class Draft:
            model='main-model'
            def __init__(self):self.calls=0
            def __call__(self,request,targets,references):
                self.calls+=1
                return {'module.py':'x = '+str(self.calls+1)+'\n'}
            def set_model(self,model):
                switched.append(model);self.model=model
        self.plan['max_attempts']=3
        self.plan['model_alternatives']=['other-model']
        self.test.side_effect=[{'status':0,'output':'ok'},
                               {'status':1,'output':'FAIL: test_alpha\nAssertionError: alpha mismatch'},
                               {'status':1,'output':'FAIL: test_beta\nAssertionError: beta mismatch'},
                               {'status':1,'output':'FAIL: test_gamma\nAssertionError: gamma mismatch'}]
        report=experiment(self.source,self.root,self.plan,Draft(),self.test,now=self.now)
        self.assertEqual(switched,['other-model'])
        self.assertEqual(report['tactics'][0]['tactic'],'targeted_repair')
        self.assertEqual(report['tactics'][1]['tactic'],'switch_model')
        self.assertTrue(report['model_switched'])
        self.assertEqual(report['state'],'tests_failed')
        self.assertEqual(report['handoff']['action'],'inspect_recorded_failures')

    def test_stuck_import_failure_authors_helper_tool(self):
        class Draft:
            model='main-model'
            def __init__(self):self.calls=0
            def __call__(self,request,targets,references):
                self.calls+=1
                return {'module.py':'x = '+str(self.calls+1)+'\n'}
            def author_tool(self,request,targets,references,failures):
                return dict(name='fallback_check',purpose='Fallback check for a missing dependency.',
                            source='def available():\n    return True\n')
        self.plan['max_attempts']=2
        self.test.side_effect=[{'status':0,'output':'ok'},
                               {'status':1,'output':'ModuleNotFoundError: No module named missing_dep'},
                               {'status':0,'output':'ok'}]
        report=experiment(self.source,self.root,self.plan,Draft(),self.test,now=self.now)
        self.assertEqual(report['state'],'awaiting_review')
        self.assertEqual(report['tool_authored'],'fallback_check')
        self.assertEqual(report['tactics'][0]['tactic'],'author_tool')
        tool_path=Path(report['workspace'])/'grove_tools'/'fallback_check.py'
        self.assertTrue(tool_path.is_file())
        self.assertIn('def available',tool_path.read_text())
        from tool_growth import snapshot
        tools=snapshot(self.root)['tools']
        self.assertEqual(len(tools),1)
        self.assertEqual(tools[0]['successful_days'],1)
        self.assertEqual(tools[0]['status'],'proposed')

    def test_handoff_recorded_when_owner_permission_needed(self):
        self.plan['max_diff_lines']=1
        self.draft.return_value={'module.py':'x = 1\ny = 2\nz = 3\nw = 4\n'}
        report=self.run_experiment()
        self.assertEqual(report['state'],'needs_permission')
        self.assertEqual(report['handoff']['action'],'review_risky_change')
        self.assertIn('needs_permission',json.loads((self.root/'latest.json').read_text())['state'])

    def test_tactics_can_be_disabled_by_plan(self):
        self.plan['max_attempts']=2
        self.plan['adaptive_tactics']=False
        self.draft.side_effect=[{'module.py':'x = 2\n'},{'module.py':'x = 3\n'}]
        self.test.side_effect=[{'status':0,'output':'ok'},
                               {'status':1,'output':'FAIL: t\nAssertionError: 1 != 2'},
                               {'status':0,'output':'ok'}]
        report=self.run_experiment()
        self.assertEqual(report['state'],'awaiting_review')
        self.assertNotIn('tactics',report)


class IdleClusterOverride(unittest.TestCase):
    def test_env_inventory_merges_only_when_plan_has_no_test_cluster(self):
        import os
        from daily_improvement import idle_cluster_override
        with patch.dict(os.environ, {'GROVE_IDLE_CLUSTER_TESTS': '/data/cluster.json'}):
            merged = idle_cluster_override({'model': 'coder'})
            self.assertEqual(merged['cluster'], {'inventory': '/data/cluster.json', 'tests': True})
            explicit = {'cluster': {'inventory': '/x.json', 'tests': True}}
            self.assertIs(idle_cluster_override(explicit), explicit)
            remote = {'cluster': {'inventory': '/elsewhere.json', 'model': 'qwen3:8b'}}
            self.assertIs(idle_cluster_override(remote), remote)
            same = {'cluster': {'inventory': '/data/cluster.json', 'model': 'qwen3:8b'}}
            merged = idle_cluster_override(same)
            self.assertTrue(merged['cluster']['tests'])
            self.assertEqual(merged['cluster']['model'], 'qwen3:8b')
        with patch.dict(os.environ, {}, clear=True):
            plan = {'model': 'coder'}
            self.assertIs(idle_cluster_override(plan), plan)
