"""Regression coverage for unknown jobs, CAS settings, presence and observability."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import Mock, patch

from activity_view import snapshot as activity
from autonomy_runtime import approve_maintenance, run_maintenance
from autonomy_settings import defaults, ensure_defaults, load, save, SettingsConflict
from autonomy_store import Store, ArtifactCache
from idle_autonomy import note_activity
from worker_monitor import monitor_status, run_once
from worker_queue import WorkerQueue, resolve_worker_job


class Reliability(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.plan={'tasks':[{'goal':'Original goal','targets':['a.py']}]}

    def test_unknown_execution_holds_existing_queue_and_rejects_new_jobs(self):
        store=Store(self.root)
        store.put('job','a'*32,dict(job_id='a'*32,state='running',fingerprint='old',payload={'old':True}))
        store.put('job','b'*32,dict(job_id='b'*32,state='queued',fingerprint='queued',payload={'next':True}))
        executed=threading.Event()
        execute=Mock(side_effect=lambda payload:(executed.set() or {'status':0}))
        queue=WorkerQueue(self.root,execute)
        self.addCleanup(queue.close)
        self.assertEqual(queue.status('a'*32)['state'],'unknown')
        self.assertTrue(queue.health()['blocked_unknown'])
        self.assertIsNone(queue._claim())
        self.assertEqual(queue.status('b'*32)['state'],'queued')
        with self.assertRaisesRegex(ValueError,'unknown prior execution'):
            queue.submit('c'*32,{'new':True})
        execute.assert_not_called()
        resolve_worker_job(self.root,'a'*32)
        queue.wake()  # Simulate the periodic metadata recheck, not authority.
        self.assertTrue(executed.wait(2))
        self.assertTrue(queue.lock.acquire(timeout=2))
        queue.lock.release()
        self.assertEqual(queue.status('a'*32)['state'],'failed')
        self.assertEqual(queue.status('b'*32)['state'],'done')
        execute.assert_called_once_with({'next':True})
        self.assertFalse(queue.health()['blocked_unknown'])

    def test_all_unknown_receipts_must_be_resolved_before_claim(self):
        store=Store(self.root)
        for identifier in ('a'*32,'b'*32):
            store.put('job',identifier,dict(job_id=identifier,state='unknown',fingerprint=identifier))
        store.put('job','c'*32,dict(job_id='c'*32,state='queued',fingerprint='c',payload={}))
        queue=WorkerQueue(self.root,Mock(return_value={'status':0}))
        self.addCleanup(queue.close)
        resolve_worker_job(self.root,'a'*32)
        self.assertIsNone(queue._claim())
        self.assertTrue(queue.health()['blocked_unknown'])
        with self.assertRaises(ValueError):resolve_worker_job(self.root,'a'*32)
        with self.assertRaises(ValueError):resolve_worker_job(self.root,'c'*32)

    def test_queue_scheduling_does_not_read_terminal_bodies_or_pending_payload_on_poll(self):
        store=Store(self.root)
        with store.connect() as db:
            for index in range(100):
                store.write(db,'job',format(index,'032x'),dict(job_id=format(index,'032x'),state='done',fingerprint='history',result={'large':'x'*8000}))
            store.write(db,'job','f'*32,dict(job_id='f'*32,state='unknown',fingerprint='unknown',payload={'large':'x'*8000}))
        queue=WorkerQueue(self.root,Mock())
        self.addCleanup(queue.close)
        with patch.object(queue.store,'rows',side_effect=AssertionError('No full archive scan')), \
             patch.object(queue.store,'get',side_effect=AssertionError('No payload read for status')):
            self.assertEqual(queue.status('f'*32)['state'],'unknown')
            self.assertEqual(queue.health()['counts']['done'],100)
            self.assertIsNone(queue._claim())
            with self.assertRaises(ValueError):queue.submit('e'*32,{})

    def test_legacy_worker_job_index_is_migrated_without_losing_receipts(self):
        path=self.root/'autonomy.sqlite3'
        receipt=dict(job_id='a'*32,state='unknown',fingerprint='legacy',payload={'private':'not in summary'})
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE records(category TEXT,id TEXT,data TEXT NOT NULL,PRIMARY KEY(category,id))')
            db.execute('INSERT INTO records VALUES (?,?,?)',('job','a'*32,json.dumps(receipt)))
            db.execute('CREATE TABLE worker_job_index(id TEXT PRIMARY KEY,state TEXT NOT NULL,fingerprint TEXT NOT NULL)')
            db.execute('INSERT INTO worker_job_index VALUES (?,?,?)',('a'*32,'unknown','legacy'))
        store=Store(self.root)
        self.assertEqual(store.get('job','a'*32),receipt)
        with store.connect() as db:
            summary=json.loads(db.execute('SELECT summary FROM worker_job_index').fetchone()[0])
        self.assertEqual(summary['state'],'unknown')
        self.assertNotIn('payload',summary)
        self.assertNotIn('private',json.dumps(summary))

    def test_identical_maintenance_approval_cannot_rearm_consumed_permission(self):
        cache=ArtifactCache(self.root)
        key=cache.put({},'approved data')
        now=time.time()
        identifier=approve_maintenance(self.root,[key],now,now+60)
        run_maintenance(self.root,identifier,now+1)
        cache.put({},'approved data')  # Same content key recreated later.
        self.assertEqual(approve_maintenance(self.root,[key],now,now+60),identifier)
        with self.assertRaisesRegex(ValueError,'unavailable or expired'):
            run_maintenance(self.root,identifier,now+2)
        self.assertIsNotNone(cache.get(key,{}))
        self.assertTrue(Store(self.root).get('maintenance',identifier)['used'])

    def test_stale_settings_save_rejected_without_mutating_edits_or_saved_goals(self):
        save(self.root,defaults(self.plan),self.plan)
        a,b=load(self.root,self.plan),load(self.root,self.plan)
        a['goals'][0]['text']='Owner edit A'
        latest=save(self.root,a,self.plan)
        b['idle_seconds']=600
        edited=deepcopy(b)
        with self.assertRaises(SettingsConflict):save(self.root,b,self.plan)
        self.assertEqual(load(self.root,self.plan),latest)
        self.assertEqual(b,edited)
        self.assertEqual(latest['goals'][0]['text'],'Owner edit A')

    def test_dashboard_returns_conflict_status_for_stale_settings(self):
        from types import SimpleNamespace
        import dashboard
        plan=json.loads(Path(dashboard.__file__).with_name('improvement.json').read_text())
        stale=save(self.root,defaults(plan),plan)
        current=deepcopy(stale)
        current['idle_seconds']=600
        save(self.root,current,plan)
        handler=Mock()
        with patch.object(dashboard,'args',SimpleNamespace(preview=False),create=True), \
             patch.object(dashboard,'studio',SimpleNamespace(root=self.root),create=True):
            dashboard.Handler.dispatch(handler,dict(action='saveAutonomySettings',session='owner',settings=stale))
        self.assertEqual(handler.reply.call_args.args[1],409)
        self.assertTrue(handler.reply.call_args.args[0]['conflict'])
        self.assertEqual(load(self.root,plan)['idle_seconds'],600)

    def test_concurrent_settings_saves_only_one_revision_wins(self):
        original=save(self.root,defaults(self.plan),self.plan)
        def publish(index):
            data=deepcopy(original)
            data['idle_seconds']=600+index
            try:
                save(self.root,data,self.plan)
                return True
            except SettingsConflict:return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(publish,range(4))),1)
        self.assertEqual(load(self.root,self.plan)['revision'],original['revision']+1)

    def test_legacy_settings_and_initial_default_persistence_preserve_owner_save(self):
        legacy=defaults(self.plan)
        legacy.pop('revision')
        (self.root/'autonomy-settings.json').write_text(json.dumps(legacy))
        self.assertEqual(load(self.root,self.plan)['revision'],0)
        owner=load(self.root,self.plan)
        owner['goals'][0]['text']='Preserve this owner goal'
        saved=save(self.root,owner,self.plan)
        self.assertEqual(saved['revision'],1)
        self.assertEqual(ensure_defaults(self.root,self.plan),saved)
        self.assertEqual(load(self.root,self.plan)['goals'][0]['text'],'Preserve this owner goal')

    def test_old_or_concurrent_activity_writes_cannot_move_timestamp_backward(self):
        note_activity(self.root,200)
        note_activity(self.root,100)
        self.assertEqual(json.loads((self.root/'improvement/user-activity.json').read_text())['time'],200)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda stamp:note_activity(self.root,stamp),range(300,340)))
        self.assertEqual(json.loads((self.root/'improvement/user-activity.json').read_text())['time'],339)
        for invalid in (True,float('nan'),float('inf'),'bad'):
            with self.assertRaises(ValueError):note_activity(self.root,invalid)

    def test_monitor_configuration_failure_is_persistent_visible_and_sanitized(self):
        source=self.root/'source'
        source.mkdir()
        (source/'improvement.json').write_text(json.dumps({'cluster':{'inventory':'private-secret-path'}}))
        result=run_once(source,self.root,now=100)
        self.assertEqual(result['state'],'degraded')
        self.assertEqual(result['category'],'configuration')
        self.assertNotIn('private-secret',json.dumps(result))
        self.assertNotIn('private-secret',(self.root/'improvement/worker-monitor.json').read_text())
        self.assertEqual(activity(self.root)['monitor']['state'],'degraded')

    def test_monitor_state_failure_does_not_disclose_exception_text(self):
        source=self._monitor_plan()
        with patch('cluster_client.Cluster',side_effect=ValueError('Authorization: Bearer secret-token')):
            result=run_once(source,self.root,now=100)
        self.assertEqual(result['category'],'state_unavailable')
        self.assertNotIn('secret-token',json.dumps(result))

    def _monitor_plan(self):
        source=self.root/'source'
        source.mkdir(exist_ok=True)
        (source/'improvement.json').write_text(json.dumps({'cluster':{'inventory':'cluster.json'}}))
        (source/'cluster.json').write_text(json.dumps({'workers':[dict(id='pi',url='http://127.0.0.1:8091',token_env='TEST_ONLY_TOKEN')]}))
        return source

    def test_monitor_recovers_and_later_failure_keeps_last_success(self):
        source=self._monitor_plan()
        cluster=Mock(workers=[{'id':'pi'}],store=Store(self.root/'improvement'))
        cluster.request.return_value={'protocol':1}
        cluster.reconcile.return_value=[]
        with patch('cluster_client.Cluster',return_value=cluster):
            result=run_once(source,self.root,now=100)
            self.assertEqual(result['state'],'healthy')
            self.assertEqual(result['last_success'],100)
            cluster.request.side_effect=ValueError('sensitive transport error')
            result=run_once(source,self.root,now=200)
            self.assertEqual(result['state'],'degraded')
            self.assertEqual(result['last_success'],100)
            self.assertEqual(result['failed'],1)
            self.assertNotIn('sensitive',json.dumps(result))
            cluster.request.side_effect=None
            result=run_once(source,self.root,now=300)
            self.assertEqual(result['state'],'healthy')
            self.assertEqual(result['last_success'],300)
        self.assertEqual(monitor_status(self.root/'improvement',now=500)['category'],'stale')

    def test_missing_corrupt_or_tampered_monitor_status_never_claims_health(self):
        root=self.root/'improvement'
        self.assertEqual(monitor_status(root)['state'],'not_started')
        root.mkdir()
        for value in ('bad','[]',json.dumps({'state':'healthy','category':'healthy','last_attempt':float('nan')})):
            (root/'worker-monitor.json').write_text(value)
            self.assertEqual(monitor_status(root)['state'],'degraded')
        (root/'worker-monitor.json').write_text(json.dumps(dict(state='healthy',category='healthy',last_attempt=100,message='Bearer secret',raw_error='secret')))
        self.assertNotIn('secret',json.dumps(monitor_status(root,now=101)))
