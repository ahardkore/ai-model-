"""Registered worker protocol tests; no Docker, real inference or remote hosts."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

from autonomy_control import update_control, OwnerPaused
from cluster_client import Cluster, RemoteTests, load_inventory
from cluster_worker import Worker, WorkerServer, make_handler, validate_job
from code_workspace import CodeWorkspace
from coding_strategy import PlanningDrafter, parse_plan


class WorkerProtocol(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.inference=Mock(return_value='synthetic answer')
        self.tests=Mock(side_effect=lambda workspace:dict(status=0,output=workspace.read('test_demo.py'),command=['docker','run','local-test-image']))
        self.worker=Worker(self.root/'worker',['local-model'],self.inference,self.tests)
        self.worker.capabilities=lambda:dict(protocol=1,durable_jobs=True,tests=True,models=['local-model'],busy=False,paused=False,host={'memory_available_bytes':1024})
        self.server=WorkerServer(('127.0.0.1',0),make_handler(self.worker,'test-only-token-'+'x'*32))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.inventory=self.root/'cluster.json'
        self.inventory.write_text(json.dumps({'workers':[dict(id='pi-test',url='http://127.0.0.1:'+str(self.server.server_port),token_env='GROVE_CLUSTER_TEST_TOKEN')]}))
        self.env=patch.dict(os.environ,{'GROVE_CLUSTER_TEST_TOKEN':'test-only-token-'+'x'*32});self.env.start();self.addCleanup(self.env.stop)
        self.cluster=Cluster(self.inventory,self.root/'coordinator')

    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)

    def test_authenticated_inference_uses_only_enabled_model(self):
        self.assertEqual(self.cluster.complete('local-model','question','policy'),'synthetic answer')
        self.assertEqual(self.inference.call_args.args[:3],('local-model','question','policy'))
        with self.assertRaisesRegex(ValueError,'No registered worker'):
            self.cluster.complete('not-installed','question','policy')

    def test_assistant_cluster_route_and_explicit_budget_reach_worker(self):
        from assistant import Assistant
        bot=Assistant({'models':{'Remote':'cluster:local-model'},'profiles':{},
                       'cluster_inventory':str(self.inventory),'cluster_state':str(self.root/'assistant-cluster')},self.root/'assistant.db')
        with patch.object(bot,'load_engine',side_effect=AssertionError('cluster must not load a local file')):
            self.assertEqual(bot._code_completion('Remote','cluster:local-model','policy','prompt',max_tokens=4096),'synthetic answer')
        self.assertEqual(self.inference.call_args.args,('local-model','prompt','policy',[],4096))
        self.assertEqual(self.inference.call_args.kwargs,{'max_tokens':4096})

    def test_general_chat_history_reaches_worker_and_legacy_fallback_is_stripped(self):
        from assistant import Assistant
        from cluster_history import fallback
        bot=Assistant({'models':{'Remote':'cluster:local-model'},'profiles':{},
                       'cluster_inventory':str(self.inventory),'cluster_state':str(self.root/'assistant-cluster')},self.root/'assistant.db')
        with patch.object(bot,'load_engine',side_effect=AssertionError('cluster must not load a local file')):
            self.assertEqual(bot.ask('hello','owner','Remote','Default'),('Remote','synthetic answer'))
            self.assertEqual(bot.ask('hello','owner','Remote','Default'),('Remote','synthetic answer'))
        self.assertEqual(self.inference.call_args.args[3],[['hello','synthetic answer']])
        self.assertNotIn('[Previous conversation',self.inference.call_args.args[2])
        self.assertEqual(self.inference.call_args.kwargs,{'max_tokens':2048})
        self.assertIn('hello',fallback('policy',[('hello','synthetic answer')]))

    def test_cluster_history_native_and_legacy_payloads(self):
        from cluster_history import MARKER
        with patch.object(self.cluster,'submit',return_value={'result':{'content':'ok'}}) as submit:
            self.worker.capabilities=lambda:dict(protocol=1,durable_jobs=True,tests=True,models=['local-model'],busy=False,paused=False,host={},chat_history=True)
            self.assertEqual(self.cluster.complete('local-model','q','policy',recent=[('old','answer')]),'ok')
            job=submit.call_args.args[1]
            self.assertEqual(job['policy'],'policy');self.assertEqual(job['recent'],[('old','answer')])
            self.worker.capabilities=lambda:dict(protocol=1,durable_jobs=True,tests=True,models=['local-model'],busy=False,paused=False,host={})
            self.assertEqual(self.cluster.complete('local-model','q','policy',recent=[('old','answer')]),'ok')
            job=submit.call_args.args[1]
            self.assertIn(MARKER,job['policy']);self.assertIn('old',job['policy']);self.assertEqual(job['recent'],[('old','answer')])

    def test_cluster_budget_defaults_and_invalid_values(self):
        self.assertEqual(self.cluster.complete('local-model','q','p'),'synthetic answer')
        self.assertEqual(self.inference.call_args.kwargs,{'max_tokens':2048})
        for budget in (0,-1,4097,True,'2048'):
            with self.subTest(budget=budget),self.assertRaisesRegex(ValueError,'budget'):
                self.cluster.complete('local-model','q','p',max_tokens=budget)
        for recent in ('bad',[('q',)],[('q','a')]*9):
            with self.subTest(recent=recent),self.assertRaisesRegex(ValueError,'history'):
                self.cluster.complete('local-model','q','p',recent=recent)
        with self.assertRaisesRegex(ValueError,'32 KiB'):
            self.cluster.complete('local-model','q','p',recent=[('x'*32000,'a')])
        self.assertEqual(self.inference.call_count,1)

    def test_tests_use_selected_copy_and_return_worker_evidence(self):
        source=self.root/'source';source.mkdir();(source/'test_demo.py').write_text('synthetic content')
        workspace=CodeWorkspace(str(source))
        try:
            runner=RemoteTests(self.cluster)
            self.assertEqual(runner(workspace)['worker'],'pi-test')
            self.assertEqual((source/'test_demo.py').read_text(),'synthetic content')
            self.assertEqual(runner.worker['id'],'pi-test')
        finally:workspace.close()

    def test_wrong_credential_never_runs_job(self):
        with patch.dict(os.environ,{'GROVE_CLUSTER_TEST_TOKEN':'incorrect-test-token-'+'z'*32}):
            with self.assertRaises(ValueError):
                self.cluster.request(self.cluster.workers[0],'/v1/jobs',{'kind':'inference','model':'local-model','question':'q','policy':''})
        self.inference.assert_not_called()

    def test_worker_pause_prevents_execution(self):
        update_control(self.worker.root,paused=True)
        with self.assertRaises(ValueError):
            self.cluster.request(self.cluster.workers[0],'/v1/jobs',{'kind':'inference','model':'local-model','question':'q','policy':''})
        self.inference.assert_not_called()

    def test_coordinator_pause_prevents_dispatch(self):
        update_control(self.cluster.state,paused=True)
        with self.assertRaises(OwnerPaused):self.cluster.complete('local-model','q','')
        self.inference.assert_not_called()

    def test_destructive_job_types_are_not_available_even_with_claimed_permission(self):
        for kind in ('shell','reboot','delete','format','install','deploy'):
            with self.assertRaises(ValueError):
                self.worker.execute(dict(kind=kind,approved=True,command='unused'))
        self.inference.assert_not_called();self.tests.assert_not_called()

    def test_busy_worker_does_not_start_another_job(self):
        self.worker.slot.acquire()
        try:
            with self.assertRaisesRegex(ValueError,'busy'):
                self.worker.execute(dict(kind='inference',model='local-model',question='q',policy=''))
        finally:self.worker.slot.release()
        self.inference.assert_not_called()

    def test_monitor_works_during_pause_but_cannot_dispatch_jobs(self):
        update_control(self.cluster.state,paused=True)
        caps=self.cluster.request(self.cluster.workers[0],'/v1/capabilities',monitor=True)
        self.assertEqual(caps['protocol'],1)
        with self.assertRaises(OwnerPaused):
            self.cluster.request(self.cluster.workers[0],'/v1/jobs',
                                 dict(kind='inference',model='local-model',question='q',policy=''),monitor=True)
        self.inference.assert_not_called()


    def test_durable_dispatch_and_receipt_survive_client_reconstruction(self):
        self.assertEqual(self.cluster.complete('local-model','q','policy'),'synthetic answer')
        rows=self.cluster.store.rows('dispatch')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['state'],'done')
        status=self.cluster.request(self.cluster.workers[0],'/v1/jobs/'+rows[0]['id'],monitor=True)
        self.assertEqual(status['state'],'done')
        self.assertNotIn('payload',status)
        repeated=self.cluster.request(self.cluster.workers[0],'/v1/jobs',dict(
            job_id=rows[0]['id'],kind='inference',model='local-model',question='q',policy='policy'))
        self.assertEqual(repeated['state'],'done')
        self.assertEqual(self.inference.call_count,1)

    def test_unknown_dispatch_blocks_resubmission_until_owner_resolution(self):
        identifier='e'*32
        self.cluster.store.put('dispatch',identifier,dict(worker='pi-test',state='unknown',updated=0))
        with self.assertRaisesRegex(ValueError,'unresolved'):
            self.cluster.complete('local-model','q','policy')
        self.inference.assert_not_called()
        self.assertEqual(self.cluster.store.get('dispatch',identifier)['state'],'unknown')

    def test_lost_submission_response_reconciles_receipt_without_replay(self):
        from cluster_client import WorkerConnectionError
        original=self.cluster.request
        def lose_response(worker,path,job=None,monitor=False):
            result=original(worker,path,job,monitor)
            if job is not None:raise WorkerConnectionError('timeout','Synthetic lost response')
            return result
        with patch.object(self.cluster,'request',side_effect=lose_response):
            with self.assertRaises(WorkerConnectionError):
                self.cluster.submit(self.cluster.workers[0],dict(kind='inference',model='local-model',question='q',policy='p'))
        row=self.cluster.store.rows('dispatch')[0]
        self.assertEqual(row['state'],'unknown')
        self.assertTrue(self.worker.queue.lock.acquire(timeout=2))
        self.worker.queue.lock.release()
        results=self.cluster.reconcile()
        self.assertEqual(results[0]['state'],'done')
        self.assertEqual(results[0]['result']['content'],'synthetic answer')
        self.assertEqual(self.inference.call_count,1)

    def test_receipt_monitoring_still_works_during_pause(self):
        update_control(self.cluster.state,paused=True)
        result=self.cluster.request(self.cluster.workers[0],'/v1/jobs/'+'f'*32,monitor=True)
        self.assertEqual(result['state'],'not_found')
        self.inference.assert_not_called()

    def test_legacy_worker_without_receipts_is_not_given_new_work(self):
        self.worker.capabilities=lambda:dict(protocol=1,tests=True,models=['local-model'])
        with self.assertRaisesRegex(ValueError,'durable receipts'):
            self.cluster.submit(self.cluster.workers[0],dict(kind='inference',model='local-model',question='q',policy='p'))
        self.inference.assert_not_called()
        self.assertEqual(self.cluster.store.rows('dispatch'),[])

    def test_concurrent_submit_and_owner_resolution_cannot_race_active_job(self):
        from concurrent.futures import ThreadPoolExecutor
        from autonomy_store import DispatchBusy
        from autonomy_admin import resolve_dispatch
        entered=threading.Event()
        release=threading.Event()
        def slow_inference(*args,**kwargs):
            entered.set()
            if not release.wait(5):raise ValueError('Test release deadline')
            return 'synthetic answer'
        self.inference.side_effect=slow_inference
        payload=dict(kind='inference',model='local-model',question='q',policy='p')
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.cluster.submit,self.cluster.workers[0],payload)
            try:
                self.assertTrue(entered.wait(2))
                identifier=self.cluster.store.pending_dispatches()[0]['id']
                with self.assertRaises(DispatchBusy):self.cluster.submit(self.cluster.workers[0],payload)
                with self.assertRaises(DispatchBusy):resolve_dispatch(self.cluster.state,identifier,'abandoned')
                self.assertEqual(self.cluster.reconcile(),[])
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5)['result']['content'],'synthetic answer')
        self.assertEqual(self.inference.call_count,1)
        self.assertEqual(self.cluster.store.pending_dispatches(),[])

    def test_malformed_done_receipt_remains_unknown_and_blocks_new_work(self):
        def response(worker,path,job=None,monitor=False):
            if path=='/v1/capabilities':return dict(protocol=1,durable_jobs=True)
            if job is not None:return dict(job_id=job['job_id'],state='done')
            raise AssertionError('Unexpected request')
        with patch.object(self.cluster,'request',side_effect=response):
            with self.assertRaisesRegex(ValueError,'Missing completed job evidence'):
                self.cluster.submit(self.cluster.workers[0],dict(kind='inference',model='local-model',question='q',policy='p'))
        rows=self.cluster.store.pending_dispatches()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['state'],'unknown')
        self.inference.assert_not_called()

    def test_reconciliation_does_not_overwrite_newer_owner_decision(self):
        identifier='d'*32
        self.cluster.store.put('dispatch',identifier,dict(worker='pi-test',state='unknown',updated=0))
        def changed_during_request(*args,**kwargs):
            self.cluster.store.put('dispatch',identifier,dict(worker='pi-test',state='abandoned',owner_resolved=True,updated=100))
            return dict(job_id=identifier,state='running')
        with patch.object(self.cluster,'request',side_effect=changed_during_request):
            self.assertEqual(self.cluster.reconcile(),[])
        self.assertEqual(self.cluster.store.get('dispatch',identifier)['state'],'abandoned')
        self.assertEqual(self.cluster.store.pending_dispatches(),[])

    def test_old_unknown_dispatch_still_blocks_after_history_window_fills(self):
        identifier='e'*32
        self.cluster.store.put('dispatch',identifier,dict(worker='pi-test',state='unknown',updated=0))
        with self.cluster.store.connect() as db:
            for index in range(1100):
                self.cluster.store.write(db,'dispatch',format(index,'032x'),dict(worker='other',state='done',updated=index))
        with self.assertRaisesRegex(ValueError,'unresolved'):
            self.cluster.complete('local-model','q','p')
        self.inference.assert_not_called()
        self.assertEqual(self.cluster.store.get('dispatch',identifier)['state'],'unknown')

    def test_removed_worker_receipts_do_not_starve_current_worker_reconciliation(self):
        identifier='f'*32
        with self.cluster.store.connect() as db:
            for index in range(1010):
                self.cluster.store.write(db,'dispatch',format(index,'032x'),dict(worker='removed',state='unknown',updated=0))
            self.cluster.store.write(db,'dispatch',identifier,dict(worker='pi-test',state='unknown',updated=0))
        result=self.cluster.reconcile()
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['job_id'],identifier)
        self.assertEqual(result[0]['state'],'unknown')
        self.assertGreater(result[0]['updated'],0)
        self.inference.assert_not_called()

    def test_read_only_preflight_does_not_dispatch(self):
        from worker_preflight import inspect_cluster
        result=inspect_cluster(self.cluster)
        self.assertTrue(result[0]['authenticated'])
        self.inference.assert_not_called()
        self.tests.assert_not_called()


class Registration(unittest.TestCase):
    def test_inventory_has_no_remote_plaintext_or_embedded_credentials(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'cluster.json'
            for url in ('http://pi.local:8091','https://user:pass@pi.local','https://pi.local/command','https://pi.local?token=secret'):
                path.write_text(json.dumps({'workers':[dict(id='pi',url=url,token_env='PI_TOKEN')]}))
                with self.assertRaises(ValueError):load_inventory(path)

    def test_snapshot_validation_and_path_conflicts(self):
        for files in ({'../outside.py':'x'},{'a':'x','a/b':'y'},{'a.py':None}):
            with self.assertRaises(ValueError):validate_job(dict(kind='tests',files=files),[])

    def test_worker_rejects_invalid_inference_budgets(self):
        for budget in (0,-1,4097,True,'2048',None):
            with self.subTest(budget=budget),self.assertRaisesRegex(ValueError,'budget'):
                validate_job(dict(kind='inference',model='known',question='q',policy='',max_tokens=budget),['known'])
        for budget in (1,2048,4096):
            self.assertEqual(validate_job(dict(kind='inference',model='known',question='q',policy='',max_tokens=budget),['known'])['max_tokens'],budget)

    def test_worker_advertises_native_chat_history(self):
        with TemporaryDirectory() as folder,patch('code_runner.available',return_value=(False,'')), \
             patch('improvement_planner.host_profile',return_value={}), \
             patch('worker_preflight.local',return_value={'image_ready':False}):
            worker=Worker(folder,['known'])
            try:self.assertIs(worker.capabilities()['chat_history'],True)
            finally:worker.queue.close()

    def test_worker_rejects_invalid_chat_history_and_counts_it_toward_limit(self):
        for recent in ('bad',{},[('q',)],[(1,'a')],[('q','a')]*9):
            with self.subTest(recent=recent),self.assertRaisesRegex(ValueError,'history'):
                validate_job(dict(kind='inference',model='known',question='q',policy='',recent=recent),['known'])
        with self.assertRaisesRegex(ValueError,'32 KiB'):
            validate_job(dict(kind='inference',model='known',question='q',policy='',recent=[('x'*32000,'a')]),['known'])
        self.assertEqual(validate_job(dict(kind='inference',model='known',question='q',policy='',recent=[('q','a')]),['known'])['recent'],[('q','a')])

    def test_unknown_model_or_inference_size_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_job(dict(kind='inference',model='unknown',question='q',policy=''),['known'])
        with self.assertRaises(ValueError):
            validate_job(dict(kind='inference',model='known',question='x'*33000,policy=''),['known'])


class PublicCodingPlan(unittest.TestCase):
    def test_public_plan_precedes_structured_draft_and_is_reused(self):
        plan=dict(changes=['Correct an observed boundary case'],verification=['Run unchanged reference tests'],limitations=['Selected-file coverage only'])
        bot=Mock();bot.cfg={'models':{'coding':'ollama:local'}}
        bot._code_completion.return_value=json.dumps(plan)
        bot.propose_code_batch.return_value={'a.py':'x = 2'}
        drafter=PlanningDrafter(bot,'coding');events=[];drafter.set_progress(lambda *args:events.append(args))
        self.assertEqual(drafter('request',{'a.py':'x = 1'},{}),{'a.py':'x = 2'})
        drafter('repair',{'a.py':'x = 2'},{})
        self.assertEqual(bot._code_completion.call_count,1)
        self.assertIn('Public implementation plan',bot.propose_code_batch.call_args.args[1])
        self.assertTrue(any(event[1]=='Public coding plan' for event in events))

    def test_task_routing_uses_the_selected_kind_and_explicit_fixed_fallback(self):
        bot=Mock();bot.cfg={'models':{'fixed':'ollama:fixed','specialist':'ollama:specialist'}}
        store=Mock();store.rows.return_value=[]
        drafter=PlanningDrafter(bot,'fixed')
        drafter.routing_config={'models':[{'name':'specialist','tasks':['research']}],'store':store,'memory':None,'fallback':'fixed'}
        drafter.set_task({'task_kind':'research'})
        self.assertEqual(drafter.model,'specialist')
        drafter.set_task({'task_kind':'writing'})
        self.assertEqual(drafter.model,'fixed')

    def test_routing_rechecks_known_fallback_limits_and_updates_public_profile(self):
        from chat_model_setup import GIB
        bot=Mock();bot.cfg={'models':{'fixed':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b',
                                      'specialist':'ollama:huihui_ai/qwen2.5-coder-abliterate:14b'}}
        store=Mock();store.rows.return_value=[]
        drafter=PlanningDrafter(bot,'fixed')
        self.assertEqual(drafter.model_profile['min_memory_bytes'],8*GIB)
        drafter.routing_config={'models':[{'name':'specialist','tasks':['research']}],'store':store,'memory':16*GIB,
                                'fallback':'fixed','fallback_memory':0,'context':32768}
        drafter.set_task({'task_kind':'research'})
        self.assertEqual(drafter.model,'specialist');self.assertEqual(drafter.model_profile['min_memory_bytes'],16*GIB)
        drafter.set_task({'task_kind':'writing'})
        self.assertEqual(drafter.model,'fixed');self.assertEqual(drafter.model_profile['min_memory_bytes'],8*GIB)
        drafter.routing_config['memory']=4*GIB
        with self.assertRaisesRegex(ValueError,'available RAM'):
            drafter.set_task({'task_kind':'writing'})
        drafter.routing_config.update(memory=8*GIB,context=32769)
        with self.assertRaisesRegex(ValueError,'context limit'):
            drafter.set_task({'task_kind':'writing'})
        bot._code_completion.assert_not_called();bot.propose_code_batch.assert_not_called()

    def test_malformed_plan_falls_back_without_fabricating_facts(self):
        bot=Mock();bot.cfg={'models':{'coding':'ollama:local'}};bot._code_completion.return_value='not json'
        drafter=PlanningDrafter(bot,'coding')
        drafter('request',{'a.py':'x'},{})
        bot.propose_code_batch.assert_called_once()
        self.assertIn('No valid public coding plan',drafter.plan['limitations'][0])
        with self.assertRaises(ValueError):parse_plan('{"changes":"not an array"}')

    def test_owner_and_idle_stops_during_planning_never_fall_back_to_drafting(self):
        from autonomy_control import IdleYielded, OwnerPaused
        for error in (OwnerPaused(),IdleYielded('waiting_for_idle')):
            with self.subTest(error=type(error).__name__):
                bot=Mock();bot.cfg={'models':{'coding':'ollama:local'}};bot._code_completion.side_effect=error
                drafter=PlanningDrafter(bot,'coding')
                with self.assertRaises(type(error)) as caught:
                    drafter('request',{'a.py':'x'},{})
                self.assertIs(caught.exception,error);self.assertIsNone(drafter.plan)
                bot.propose_code_batch.assert_not_called()


class HarmReview(unittest.TestCase):
    def test_model_cannot_authorize_its_own_risky_plan(self):
        from coding_strategy import OwnerReviewRequired
        # Even an otherwise malformed plan carrying the risk flag must stop.
        with self.assertRaises(OwnerReviewRequired):
            parse_plan('{"requires_owner_permission":true,"approved":true}')
        bot=Mock();bot.cfg={'models':{'coding':'ollama:local'}}
        bot._code_completion.return_value='{"requires_owner_permission":true}'
        with self.assertRaises(OwnerReviewRequired):
            PlanningDrafter(bot,'coding')('request',{'a.py':'x'},{})
        bot.propose_code_batch.assert_not_called()

    def test_experiment_records_permission_needed_without_candidate(self):
        from datetime import datetime,timezone
        from coding_strategy import OwnerReviewRequired
        from daily_improvement import experiment
        with TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source';source.mkdir();(source/'a.py').write_text('x = 1')
            draft=Mock(side_effect=OwnerReviewRequired('possible harmful impact'))
            test=Mock(return_value={'status':0})
            report=experiment(source,root/'runs',{'tasks':[{'goal':'Test impact','targets':['a.py']}]},
                              draft,test,datetime(2026,12,22,tzinfo=timezone.utc))
            self.assertEqual(report['state'],'needs_permission')
            self.assertEqual(test.call_count,1)
            self.assertEqual((Path(report['workspace'])/'a.py').read_text(),'x = 1')
