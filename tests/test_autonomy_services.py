"""Autonomy services tested offline; no host execution of generated code."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import Mock, patch

from autonomy_admin import resolve_dispatch
from autonomy_briefing import briefing
from autonomy_runtime import Resources, approve_maintenance, repeated, route, run_maintenance
from autonomy_settings import defaults, goal_plan, validate
from autonomy_store import ArtifactCache, Store, digest
from daily_improvement import experiment
from experiment_evidence import propose, review
from worker_monitor import heartbeat, snapshot
from worker_preflight import matches
from worker_queue import WorkerQueue


class Services(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=Store(self.root)

    def test_atomic_budget_cannot_be_oversubscribed(self):
        def charge(_):
            try:
                self.store.reserve({'model_calls':3},model_calls=1)
                return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(charge,range(12))),3)
        with self.assertRaises(ValueError):self.store.reserve({},model_calls=1)

    def test_regression_intake_deduplicates_without_raw_output(self):
        first=self.store.failure('scoped-task',1,'source-digest')
        second=self.store.failure('scoped-task',1,'source-digest')
        self.assertEqual(first,second)
        rows=self.store.rows('regression')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['count'],2)
        self.assertEqual(rows[0]['state'],'proposed')
        self.assertNotIn('output',rows[0])
        self.assertIsNone(self.store.failure('task',0,'source'))

    def test_evaluation_failures_are_consumed_once_without_prompt_storage(self):
        report={'model':'private/local/model.npz','results':[
            {'prompt':'private user content','accept':['private expected'],'passed':False},
            {'prompt':'passed case','accept':['yes'],'passed':True}]}
        self.store.intake_evaluation(report,'one-event')
        self.store.intake_evaluation(report,'one-event')
        rows=self.store.rows('regression')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['count'],1)
        self.assertNotIn('private',json.dumps(rows))
        self.store.intake_evaluation(report,'second-event')
        self.assertEqual(self.store.rows('regression')[0]['count'],2)

    def test_content_addressed_cache_binds_context_and_checks_corruption(self):
        cache=ArtifactCache(self.root)
        context={'source':'abc','runner':'pinned','dependencies':['stdlib'],'environment':'test'}
        key=cache.put(context,{'a.py':'x=1'})
        self.assertEqual(cache.get(key,context),{'a.py':'x=1'})
        with self.assertRaises(ValueError):cache.get(key,dict(context,runner='changed'))
        (cache.root/(key+'.json')).write_text(json.dumps({'context':context,'content':{'a.py':'tampered'}}))
        with self.assertRaises(ValueError):cache.get(key,context)
        with self.assertRaises(ValueError):cache.get('../escape',context)

    def test_resource_admission_reserves_calls_and_enforces_storage(self):
        resources=Resources(self.root,{'model_calls':1,'runtime_seconds':300,'storage_bytes':100000})
        resources.reserve('model')
        with self.assertRaisesRegex(ValueError,'budget'):resources.reserve('model')
        (self.root/'large').write_bytes(b'x'*100001)
        with self.assertRaisesRegex(ValueError,'storage'):resources.reserve('tests')

    def test_measured_model_routing_is_owner_scoped_and_memory_aware(self):
        models=[{'name':'small','min_memory_bytes':10},{'name':'large','min_memory_bytes':100}]
        history=[{'model':'small','task_kind':'coding','passed':True,'seconds':4},
                 {'model':'large','task_kind':'coding','passed':True,'seconds':1}]
        self.assertEqual(route(models,history,'coding',50),'small')
        self.assertEqual(route(models,history,'coding',200),'large')
        with self.assertRaises(ValueError):route(models,history,'coding',0)
        with self.assertRaises(ValueError):route(models,history,'unsupported',200)

    def test_model_routing_explores_after_failures_and_ignores_malformed_measurements(self):
        models=[{'name':'failed'},{'name':'untried'},{'name':'proven'}]
        history=[{'model':'failed','task_kind':'coding','passed':False,'seconds':1},
                 {'model':'proven','task_kind':'coding','passed':True,'seconds':3},
                 {'model':'proven','task_kind':'coding','passed':True,'seconds':4},
                 {'model':'proven','task_kind':'coding','passed':True,'seconds':float('nan')},
                 {'model':'untried','task_kind':'coding','passed':'yes','seconds':0}]
        self.assertEqual(route(models,history,'coding'),'proven')
        self.assertEqual(route(models[:2],history,'coding'),'untried')
        self.assertEqual(route(models,history,'coding',configured={'failed':'ollama:failed','untried':'ollama:untried'}),'untried')
        with self.assertRaisesRegex(ValueError,'distinct'):route([models[0],models[0]],[],'coding')
        with self.assertRaisesRegex(ValueError,'No configured model'):route(models,history,'coding',configured={'failed':'ollama:'})

    def test_task_model_selection_honors_labels_and_explicit_fallbacks(self):
        from autonomy_runtime import ModelSetupError, model_for_task
        configured={'fixed':'ollama:fixed','specialist':'ollama:specialist','large':'ollama:large'}
        plan={'model':'fixed','routing_models':[{'name':'specialist','tasks':['research']},
                                                {'name':'large','tasks':['coding'],'min_memory_bytes':100}]}
        self.assertEqual(model_for_task(plan,{'task_kind':'research'},configured),'specialist')
        self.assertEqual(model_for_task(plan,{'task_kind':'writing'},configured),'fixed')
        with self.assertRaises(ModelSetupError):model_for_task(plan,{'task_kind':'coding'},configured,available_memory=50)
        self.assertEqual(model_for_task({'routing_models':[{'name':'specialist','tasks':['research']}]},
                                        {'task_kind':'research'},configured),'specialist')
        with self.assertRaises(ModelSetupError):model_for_task({'model':'missing'},{},configured)

    def test_explicit_cluster_model_never_falls_back_to_local(self):
        from autonomy_runtime import model_for_task
        plan={'model':'fixed','routing_models':[{'name':'fixed'}],
              'cluster':{'inventory':'cluster.json','model':'remote-tag'}}
        self.assertEqual(model_for_task(plan,{'task_kind':'coding'},{'fixed':'ollama:fixed'}),'Cluster coding')

    def test_known_coding_models_enforce_suitability_ram_and_context(self):
        from autonomy_runtime import ModelSetupError, model_for_task
        from chat_model_setup import GIB
        configured={'tiny':'ollama:qwen2.5:0.5b','standard':'ollama:qwen2.5:1.5b','capable':'ollama:qwen2.5:3b',
                    'q7':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b',
                    'q14':'ollama:huihui_ai/qwen2.5-coder-abliterate:14b',
                    'q30':'ollama:huihui_ai/qwen3-coder-abliterated:30b',
                    'custom':'ollama:custom','gguf':'custom.gguf','remote':'cluster:worker-tag'}
        for name in ('tiny','standard'):
            with self.subTest(name=name), self.assertRaisesRegex(ModelSetupError,'not suitable'):
                model_for_task({'model':name},{},configured,available_memory=64*GIB)
        for name,floor in (('capable',4*GIB),('q7',8*GIB),('q14',16*GIB),('q30',24*GIB)):
            with self.subTest(name=name):
                self.assertEqual(model_for_task({'model':name},{},configured,available_memory=floor),name)
                with self.assertRaisesRegex(ModelSetupError,'available RAM'):
                    model_for_task({'model':name},{},configured,available_memory=floor-1)
        for name in ('custom','gguf','remote'):
            self.assertEqual(model_for_task({'model':name},{},configured,available_memory=None,context=999999),name)
        with self.assertRaisesRegex(ModelSetupError,'could not measure'):
            model_for_task({'model':'q7'},{},configured,available_memory=None)
        with self.assertRaisesRegex(ModelSetupError,'could not measure'):
            model_for_task({'model':'custom','model_min_memory_bytes':100},{},configured)
        self.assertEqual(model_for_task({'model':'custom','model_min_memory_bytes':100},{},configured,available_memory=100),'custom')
        self.assertEqual(model_for_task({'model':'q7','model_min_memory_bytes':GIB},{},configured,available_memory=GIB),'q7')
        with self.assertRaisesRegex(ModelSetupError,'context limit'):
            model_for_task({'model':'q7'},{},configured,available_memory=8*GIB,context=32769)
        self.assertEqual(model_for_task({'model':'q7'},{},configured,available_memory=8*GIB,context='32768'),'q7')
        self.assertEqual(model_for_task({'model':'q30'},{},configured,available_memory=24*GIB,context=262144),'q30')
        with self.assertRaisesRegex(ModelSetupError,'positive integer'):
            model_for_task({'model':'q7'},{},configured,available_memory=8*GIB,context=False)

    def test_known_routes_skip_ineligible_models_without_silent_fixed_fallback(self):
        from autonomy_runtime import ModelSetupError, model_for_task
        from chat_model_setup import GIB
        configured={'fixed':'ollama:fixed','tiny':'ollama:qwen2.5:0.5b',
                    'q7':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b',
                    'q14':'ollama:huihui_ai/qwen2.5-coder-abliterate:14b'}
        plan={'model':'fixed','routing_models':[{'name':'tiny'},{'name':'q14'},{'name':'q7'}]}
        self.assertEqual(model_for_task(plan,{},configured,available_memory=8*GIB),'q7')
        with self.assertRaisesRegex(ModelSetupError,'not suitable'):
            model_for_task({'model':'fixed','routing_models':[{'name':'tiny'}]}, {},configured,available_memory=64*GIB)
        with self.assertRaisesRegex(ModelSetupError,'available RAM'):
            model_for_task({'model':'fixed','routing_models':[{'name':'q14'}]}, {},configured,available_memory=8*GIB)
        self.assertEqual(model_for_task({'model':'fixed','routing_models':[{'name':'q14','min_memory_bytes':GIB}]}, {},configured,available_memory=GIB),'q14')
        with self.assertRaisesRegex(ModelSetupError,'No explicitly configured routing model'):
            model_for_task({'model':'fixed','routing_models':[{'name':'q14'}]}, {},configured,available_memory=8*GIB)
        self.assertEqual(model_for_task(plan,{'task_kind':'research'},configured,available_memory=0),'fixed')
        self.assertEqual(model_for_task({'cluster':{'model':'remote'},'model':'tiny'}, {},configured,available_memory=0),'Cluster coding')

    def test_guarded_repeats_yield_before_next_sample_when_owner_returns(self):
        from autonomy_control import OwnerPaused
        from autonomy_runtime import guarded_tests
        from autonomy_settings import save
        from idle_autonomy import note_activity
        data_root=self.root/'grove-data'
        state=data_root/'improvement'
        plan={'tasks':[{'goal':'Scoped test','targets':['a.py']}]}
        save(data_root,defaults(plan),plan)
        now=time.time()
        note_activity(data_root,now-301)
        resources=Mock()
        def first_sample(workspace):
            note_activity(data_root,now)
            return {'status':0,'worker':'local-test'}
        test=Mock(side_effect=first_sample)
        run=guarded_tests(test,resources,state)
        with patch.dict(os.environ,GROVE_IDLE_RUN='1'), patch('idle_autonomy.time.time',return_value=now):
            with self.assertRaises(OwnerPaused):repeated(run,None,3)
        self.assertEqual(test.call_count,1)
        resources.reserve.assert_called_once_with('tests')

    def test_guarded_test_obeys_pause_before_reserving_or_running(self):
        from autonomy_control import OwnerPaused,update_control
        from autonomy_runtime import guarded_tests
        resources=Mock()
        test=Mock()
        update_control(self.root,paused=True)
        with self.assertRaises(OwnerPaused):guarded_tests(test,resources,self.root)(None)
        resources.reserve.assert_not_called()
        test.assert_not_called()

    def test_guarded_test_preserves_image_pin_and_requirements_hook(self):
        from autonomy_runtime import guarded_tests
        resources=Mock()
        test=Mock(return_value={'status':0})
        run=guarded_tests(test,resources,self.root,'sha256:'+'a'*64)
        run.set_requirements({'architecture':'aarch64'})
        test.set_requirements.assert_called_once_with({'architecture':'aarch64'})
        run('workspace')
        test.assert_called_once_with('workspace',image_id='sha256:'+'a'*64)

    def test_repeat_benchmarks_pin_worker_and_expose_samples(self):
        test=Mock(return_value={'status':0,'worker':'same'})
        result=repeated(test,None,3)
        self.assertEqual(len(result['samples']),3)
        self.assertEqual(result['worker'],'same')
        test.side_effect=[{'status':0,'worker':'one'},{'status':0,'worker':'two'}]
        with self.assertRaisesRegex(ValueError,'worker changed'):repeated(test,None,2)

    def test_maintenance_requires_exact_scope_active_window_and_is_single_use(self):
        cache=ArtifactCache(self.root)
        key=cache.put({'a':1},{'data':'kept until exact approval'})
        other=cache.put({'a':2},{'data':'not approved'})
        now=time.time()
        identifier=approve_maintenance(self.root,[key],now,now+60)
        with self.assertRaises(ValueError):run_maintenance(self.root,identifier,now=now-1)
        self.assertEqual(run_maintenance(self.root,identifier,now=now+1),[key])
        self.assertIsNotNone(cache.get(other,{'a':2}))
        with self.assertRaises(ValueError):run_maintenance(self.root,identifier,now=now+2)
        with self.assertRaises(ValueError):approve_maintenance(self.root,['../outside'],now,now+60)

    def test_owner_pause_applies_to_maintenance(self):
        from autonomy_control import update_control, OwnerPaused
        cache=ArtifactCache(self.root)
        key=cache.put({},'evidence')
        now=time.time()
        identifier=approve_maintenance(self.root,[key],now,now+60)
        update_control(self.root,paused=True)
        with self.assertRaises(OwnerPaused):run_maintenance(self.root,identifier,now=now+1)
        self.assertIsNotNone(cache.get(key,{}))

    def test_capability_requirements_do_not_infer_unknown_resources(self):
        caps=dict(host={'memory_available_bytes':100},preflight=dict(
            architecture='aarch64',disk_free_bytes=200,test_image_id='pinned',dependencies=['stdlib']))
        self.assertTrue(matches(caps,dict(architecture='aarch64',min_memory_bytes=100,dependencies=['stdlib'])))
        self.assertFalse(matches(caps,dict(architecture='x86_64')))
        self.assertFalse(matches(caps,dict(min_memory_bytes=101)))
        self.assertFalse(matches(caps,dict(dependencies=['missing'])))
        with self.assertRaises(ValueError):matches(caps,dict(arbitrary_shell=True))

    def test_heartbeats_back_off_and_staleness_is_explicit(self):
        cluster=Mock(workers=[{'id':'pi'}],store=self.store)
        cluster.request.side_effect=ValueError('offline')
        heartbeat(cluster,now=100)
        heartbeat(cluster,now=101)
        self.assertEqual(cluster.request.call_count,1)
        self.assertTrue(snapshot(self.store,now=101)[0]['stale'])
        cluster.request.side_effect=None
        cluster.request.return_value={'protocol':1}
        heartbeat(cluster,now=103)
        self.assertFalse(snapshot(self.store,now=104)[0]['stale'])
        self.assertTrue(snapshot(self.store,now=300)[0]['stale'])

    def test_test_image_is_resolved_read_only_and_never_pulled(self):
        from code_runner import pin_image
        image='sha256:'+'a'*64
        with patch('code_runner.available',return_value=(True,'owner-local-image')), \
             patch('code_runner.subprocess.run',return_value=Mock(returncode=0,stdout=image+'\n')) as inspect:
            self.assertEqual(pin_image(),image)
            command=inspect.call_args.args[0]
            self.assertIn('inspect',command)
            self.assertNotIn('pull',command)
        with patch('code_runner.available',return_value=(True,'owner-local-image')), \
             patch('code_runner.subprocess.run',return_value=Mock(returncode=1,stdout='')):
            with self.assertRaises(ValueError):pin_image()

    def test_owner_resolution_is_explicit_and_audited(self):
        identifier='a'*32
        self.store.put('dispatch',identifier,dict(worker='pi',state='unknown'))
        result=resolve_dispatch(self.root,identifier,'abandoned')
        self.assertTrue(result['owner_resolved'])
        self.assertEqual(result['state'],'abandoned')
        with self.assertRaises(ValueError):resolve_dispatch(self.root,identifier,'abandoned')

    def test_read_only_briefing_does_not_create_storage(self):
        absent=self.root/'absent'
        self.assertEqual(briefing(absent)['experiments'],0)
        self.assertFalse(absent.exists())


class GoalGraph(unittest.TestCase):
    def setUp(self):
        self.plan={'tasks':[{'goal':'one','targets':['a.py']},{'goal':'two','targets':['b.py']}]}
        self.settings=defaults(self.plan)

    def test_dependencies_wait_for_owner_completion(self):
        self.settings['goals'][1]['depends_on']=['goal-1']
        clean=validate(self.settings,self.plan)
        self.assertEqual(len(goal_plan(self.plan,clean)['tasks']),1)
        self.settings['goals'][0]['completed']=True
        selected=goal_plan(self.plan,validate(self.settings,self.plan))['tasks']
        self.assertEqual(len(selected),1)
        self.assertEqual(selected[0]['owner_goal'],'goal-2')

    def test_unknown_self_and_cyclic_dependencies_are_rejected(self):
        for dependencies in (['missing'],['goal-1']):
            self.settings['goals'][0]['depends_on']=dependencies
            with self.assertRaises(ValueError):validate(self.settings,self.plan)
        self.settings['goals'][0]['depends_on']=['goal-2']
        self.settings['goals'][1]['depends_on']=['goal-1']
        with self.assertRaises(ValueError):validate(self.settings,self.plan)

    def test_criteria_are_carried_to_scoped_plan_without_new_paths(self):
        self.settings['goals'][0]['criteria']='Pass the unchanged reference suite'
        task=goal_plan(self.plan,validate(self.settings,self.plan))['tasks'][0]
        self.assertIn('Pass the unchanged reference suite',task['goal'])
        self.assertEqual(task['targets'],['a.py'])


class Queue(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.completed=threading.Event()
        def execute(payload):
            self.completed.set()
            return {'status':0,'output':'synthetic'}
        self.execute=Mock(side_effect=execute)
        self.queue=WorkerQueue(self.root,self.execute)
        self.addCleanup(self.queue.close)

    def wait_done(self,identifier):
        self.assertTrue(self.completed.wait(2))
        # Wait on the queue lock, not arbitrary sleep/poll loops.
        self.assertTrue(self.queue.lock.acquire(timeout=2))
        self.queue.lock.release()
        return self.queue.status(identifier)

    def test_durable_receipt_is_idempotent_and_payload_is_not_public(self):
        identifier='b'*32
        payload={'kind':'tests','files':{'a.py':'synthetic private source'}}
        self.queue.submit(identifier,payload)
        result=self.wait_done(identifier)
        self.assertEqual(result['state'],'done')
        self.assertNotIn('payload',result)
        self.queue.submit(identifier,payload)
        self.assertEqual(self.execute.call_count,1)
        with self.assertRaises(ValueError):self.queue.submit(identifier,{'different':True})

    def test_restart_marks_running_unknown_and_never_replays_it(self):
        self.queue.close()
        self.queue.store.put('job','c'*32,dict(job_id='c'*32,state='running',fingerprint='x',payload={'test':1}))
        restarted=WorkerQueue(self.root,self.execute)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.status('c'*32)['state'],'unknown')
        self.execute.assert_not_called()

    def test_restart_runs_only_unstarted_queued_payload(self):
        self.queue.close()
        identifier='e'*32
        self.queue.store.put('job',identifier,dict(job_id=identifier,state='queued',fingerprint='x',payload={'test':1}))
        restarted=WorkerQueue(self.root,self.execute)
        self.addCleanup(restarted.close)
        self.assertTrue(self.completed.wait(2))
        self.assertTrue(restarted.lock.acquire(timeout=2))
        restarted.lock.release()
        self.assertEqual(restarted.status(identifier)['state'],'done')
        self.assertEqual(self.execute.call_count,1)

    def test_second_worker_cannot_take_same_queue(self):
        with self.assertRaisesRegex(ValueError,'owns this queue'):WorkerQueue(self.root,self.execute)

    def test_unknown_and_invalid_receipts_do_not_execute(self):
        self.assertEqual(self.queue.status('d'*32)['state'],'not_found')
        with self.assertRaises(ValueError):self.queue.status('../escape')
        self.execute.assert_not_called()


class EvidenceWorkflow(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source=Path(self.temp.name)/'source'
        self.source.mkdir()
        (self.source/'a.py').write_text('x = 1\n')
        (self.source/'test_reference.py').write_text('immutable reference\n')
        self.root=Path(self.temp.name)/'runs'
        self.plan=dict(evidence_workflow=True,benchmark_repetitions=2,tasks=[dict(
            goal='Correct demonstrated bug',targets=['a.py'],references=['test_reference.py'])])
        self.draft=Mock(return_value={'a.py':'x = 2\n'})
        self.draft.propose_regression.return_value=dict(test='import unittest\n',rationale='A boundary defect',expected_failure='x is 1')
        self.draft.review_candidate.return_value=dict(verdict='approve',requires_owner_permission=False,concerns=[])
        def isolated(workspace):
            # Injection is an oracle, not execution of the proposed test/code.
            repro=workspace.read('test_grove_proposed_regression.py')
            if repro is not None:return dict(status=1 if workspace.read('a.py')=='x = 1\n' else 0,output='synthetic',worker='same')
            return dict(status=0,output='synthetic',worker='same')
        self.test=Mock(side_effect=isolated)

    def run_experiment(self):
        return experiment(self.source,self.root,self.plan,self.draft,self.test,
                          now=datetime(2026,12,22,tzinfo=timezone.utc))

    def test_reproduction_review_benchmarks_and_release_bundle_are_separate(self):
        result=self.run_experiment()
        self.assertEqual(result['state'],'awaiting_review')
        self.assertEqual(result['reproduction']['baseline']['status'],1)
        self.assertEqual(result['reproduction']['candidate']['status'],0)
        self.assertEqual(len(result['benchmarks']['baseline']['samples']),2)
        self.assertEqual(result['review']['verdict'],'approve')
        folder=Path(result['workspace']).parent
        manifest=json.loads((folder/'release-candidate.json').read_text())
        self.assertEqual(manifest['deployment'],'requires human approval')
        self.assertTrue((folder/'originals.json').is_file())
        self.assertFalse((Path(result['workspace'])/'test_grove_proposed_regression.py').exists())
        self.assertEqual((Path(result['workspace'])/'test_reference.py').read_text(),'immutable reference\n')
        self.assertEqual((self.source/'a.py').read_text(),'x = 1\n')

    def test_no_failing_reproduction_means_no_repair(self):
        self.test.side_effect=lambda workspace:dict(status=0,output='synthetic')
        result=self.run_experiment()
        self.assertEqual(result['state'],'no_reproduction')
        self.draft.assert_not_called()
        self.draft.review_candidate.assert_not_called()

    def test_advisory_review_cannot_approve_harm(self):
        self.draft.review_candidate.return_value=dict(verdict='approve',requires_owner_permission=True,concerns=[])
        self.assertEqual(self.run_experiment()['state'],'needs_permission')

    def test_budget_exhaustion_is_not_a_code_regression(self):
        from autonomy_runtime import BudgetExhausted
        self.test.side_effect=BudgetExhausted('Daily resource budget exhausted')
        result=self.run_experiment()
        self.assertEqual(result['state'],'budget_exhausted')
        self.assertEqual(Store(self.root).rows('regression'),[])
        self.draft.assert_not_called()

    def test_reviewer_uncertainty_is_not_candidate_acceptance(self):
        self.draft.review_candidate.return_value=dict(verdict='uncertain',requires_owner_permission=False,concerns=['Needs evidence'])
        self.assertEqual(self.run_experiment()['state'],'review_changes_requested')

    def test_source_artifacts_are_reused_but_tests_are_never_skipped(self):
        self.plan['_idle_run']=True
        first=self.run_experiment()
        count=self.test.call_count
        second=self.run_experiment()
        self.assertFalse(first['source_cache_hit'])
        self.assertTrue(second['source_cache_hit'])
        self.assertGreater(self.test.call_count,count)

    def test_model_evidence_is_bounded_and_malformed_review_is_rejected(self):
        bot=Mock(cfg={'models':{'local':'ollama:configured'}})
        bot._code_completion.return_value=json.dumps({'test':'x'*16001,'rationale':'x','expected_failure':'x'})
        with self.assertRaises(ValueError):propose(bot,'local',{}, {}, {}, {})
        bot._code_completion.return_value='{"verdict":"deploy","concerns":[],"requires_owner_permission":false}'
        with self.assertRaises(ValueError):review(bot,'local',{}, {}, {}, {})
