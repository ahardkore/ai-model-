"""Evidence-based selection tests. No real model, Docker, or network."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from improvement_planner import comparison, host_profile, read_history, select_task, source_digest, task_id
from daily_improvement import experiment
from test_improvement_memory import MemoryBaseline
from test_improvement_internet import InternetBaseline


class Planner(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.source=Path(self.temp.name)/'source';self.source.mkdir()
        for name in ('a.py','b.py'):
            (self.source/name).write_text('x = 1\n')
        self.tasks=[dict(goal='Improve '+name,targets=[name]) for name in ('a.py','b.py')]
        self.root=Path(self.temp.name)/'runs'
        self.host={'memory_available_bytes':1024**3}

    def test_new_tasks_and_source_changes_are_prioritized(self):
        first,_=select_task(self.source,self.tasks,[],self.host)
        self.assertEqual(first['task_id'],task_id(self.tasks[0]))
        history=[dict(day='2026-12-22',task_id=first['task_id'],source_digest=first['source_digest'],state='no_change')]
        next_task,_=select_task(self.source,self.tasks,history,self.host)
        self.assertEqual(next_task['task_id'],task_id(self.tasks[1]))
        before=source_digest(self.source,self.tasks[0])
        (self.source/'a.py').write_text('x = 2\n')
        self.assertNotEqual(before,source_digest(self.source,self.tasks[0]))

    def test_corrupt_history_does_not_break_planning(self):
        folder=self.root/'2026-12-22-test';folder.mkdir(parents=True)
        (folder/'report.json').write_text('not json')
        self.assertEqual(read_history(self.root),[])
        (folder/'report.json').write_text('{"day":"2026-12-22","baseline":null}')
        self.assertEqual(read_history(self.root)[0]['baseline'],{})

    def test_idle_excludes_unchanged_pending_review_but_manual_planning_can_inspect_it(self):
        from autonomy_store import Store
        task=self.tasks[0]
        digest=source_digest(self.source,task)
        row=dict(day='2026-12-22',task_id=task_id(task),source_digest=digest,state='awaiting_review')
        chosen,backlog=select_task(self.source,[task],[row],self.host,exclude_pending=True)
        self.assertIsNone(chosen); self.assertEqual(backlog[0]['blocked'],'pending_review')
        self.assertEqual(select_task(self.source,[task],[row],self.host)[0]['task_id'],task_id(task))
        chosen,_=select_task(self.source,self.tasks,[row],self.host,exclude_pending=True)
        self.assertEqual(chosen['task_id'],task_id(self.tasks[1]))
        self.assertIsNotNone(select_task(self.source,[task],[dict(row,owner_review='rejected')],self.host,exclude_pending=True)[0])
        self.assertIsNone(select_task(self.source,[task],[dict(row,owner_review='accepted')],self.host,exclude_pending=True)[0])
        (self.source/'a.py').write_text('changed\n')
        self.assertIsNotNone(select_task(self.source,[task],[row],self.host,exclude_pending=True)[0])

    def test_later_failed_attempt_does_not_clear_older_pending_review(self):
        task=self.tasks[0];digest=source_digest(self.source,task);identifier=task_id(task)
        pending=dict(day='2026-12-22',started='2026-12-22T01:00:00Z',task_id=identifier,source_digest=digest,state='awaiting_review')
        failure=dict(day='2026-12-23',started='2026-12-23T01:00:00Z',task_id=identifier,source_digest=digest,state='error')
        chosen,backlog=select_task(self.source,[task],[failure,pending],self.host,exclude_pending=True)
        self.assertIsNone(chosen);self.assertEqual(backlog[0]['blocked'],'pending_review')
        self.assertIsNotNone(select_task(self.source,[task],[failure,pending],self.host)[0])
        self.assertIsNotNone(select_task(self.source,[task],[failure,dict(pending,owner_review='rejected')],self.host,exclude_pending=True)[0])
        self.assertIsNone(select_task(self.source,[task],[failure,dict(pending,owner_review='accepted')],self.host,exclude_pending=True)[0])

    def test_all_matching_candidates_require_resolution_and_reverted_source_restores_hold(self):
        task=self.tasks[0];digest=source_digest(self.source,task);identifier=task_id(task)
        old=dict(day='2026-12-21',task_id=identifier,source_digest=digest,state='awaiting_review')
        rejected=dict(day='2026-12-22',task_id=identifier,source_digest=digest,state='review_changes_requested',owner_review='rejected')
        different=dict(day='2026-12-23',task_id=identifier,source_digest='different',state='no_change')
        self.assertIsNone(select_task(self.source,[task],[different,rejected,old],self.host,exclude_pending=True)[0])
        self.assertIsNotNone(select_task(self.source,[task],[different,rejected,dict(old,owner_review='rejected')],self.host,exclude_pending=True)[0])

    def test_model_ineligible_tasks_are_skipped_even_for_manual_planning(self):
        def choose(task):
            if task['targets']==['a.py']:
                raise ValueError('No explicitly configured model for this task')
            return 'configured'
        chosen,backlog=select_task(self.source,self.tasks,[],self.host,model_for_task=choose)
        self.assertEqual(chosen['task_id'],task_id(self.tasks[1]));self.assertEqual(chosen['model'],'configured')
        self.assertEqual(backlog[0]['blocked'],'needs_model_setup');self.assertNotIn('model',backlog[0])
        self.assertIn('explicitly configured',backlog[0]['model_error'])
        self.assertEqual(backlog[1]['model'],'configured');self.assertNotIn('model_error',backlog[1])
        self.assertIsNone(select_task(self.source,[self.tasks[0]],[],self.host,model_for_task=choose)[0])

    def test_history_rejects_symlinked_reports_and_loads_owner_reviews(self):
        from autonomy_store import Store
        identifier='2026-12-22-'+'a'*12
        folder=self.root/identifier;folder.mkdir(parents=True)
        (folder/'report.json').write_text(json.dumps(dict(day='2026-12-22',state='awaiting_review',experiment_id=identifier)))
        Store(self.root).put('owner-review',identifier,dict(decision='rejected'))
        self.assertEqual(read_history(self.root)[0]['owner_review'],'rejected')
        if os.name != 'nt':
            target=self.source/'secret';target.write_text(json.dumps(dict(day='2026-12-23',goal='secret')))
            linked=self.root/('2026-12-23-'+'b'*12);linked.mkdir();(linked/'report.json').symlink_to(target)
            self.assertEqual(len(read_history(self.root)),1)

    def test_no_false_improvement_claim_from_two_passing_runs(self):
        result=comparison({'status':0},{'status':0},1.0,0.5)
        self.assertEqual(result['outcome'],'both_pass_no_correctness_improvement_established')
        self.assertIn('noisy',result['timing_note'])
        self.assertEqual(comparison({'status':1},{'status':0},1,2)['outcome'],
                         'baseline_failure_resolved_on_selected_tests')

    def test_backlog_and_lessons_persist_across_days(self):
        plan={'autonomous_planner':True,'tasks':[self.tasks[0]]}
        draft=Mock(return_value={'a.py':'x = 2\n'})
        test=Mock(return_value={'status':0,'output':'synthetic'})
        day=datetime(2026,12,22,tzinfo=timezone.utc)
        with patch('improvement_planner.host_profile',return_value=self.host):
            first=experiment(self.source,self.root,plan,draft,test,now=day)
            second=experiment(self.source,self.root,plan,draft,test,now=day+timedelta(days=1))
        self.assertEqual(second['prior_lessons'][0]['day'],first['day'])
        self.assertEqual(second['prior_lessons'][0]['decision']['candidate']['kind'],'passed')
        self.assertIn('Prior experiment evidence',draft.call_args.args[0])
        self.assertIn('"kind":"passed"',draft.call_args.args[0])
        self.assertTrue((self.root/'backlog.json').exists())
        self.assertEqual((self.source/'a.py').read_text(),'x = 1\n')
        self.assertEqual(second['comparison']['outcome'],'both_pass_no_correctness_improvement_established')
        self.assertEqual(json.loads((self.root/'backlog.json').read_text())['tasks'][0]['prior_attempts'],1)

    def test_host_profile_has_real_capacity_snapshot(self):
        profile=host_profile(self.source)
        self.assertGreaterEqual(profile['cpus'],1)
        self.assertGreater(profile['disk_free_bytes'],0)


class ThermalState(unittest.TestCase):
    def setUp(self):
        import improvement_planner
        improvement_planner._thermal_cache.clear()
        self.addCleanup(improvement_planner._thermal_cache.clear)

    def test_thermal_state_reads_temperature_and_flags_once_per_window(self):
        import improvement_planner
        calls = []

        def fake_celsius():
            calls.append(1)
            return 55.5

        flags = dict(raw=0x50005, undervolt_now=True, capped_now=False, throttled_now=True)
        with patch.object(improvement_planner, '_cpu_celsius', fake_celsius), \
             patch.object(improvement_planner, '_throttle_flags', return_value=flags):
            state = improvement_planner.thermal_state()
            again = improvement_planner.thermal_state()
        self.assertEqual(state, dict(celsius=55.5, throttled=flags))
        self.assertIs(again, state)
        self.assertEqual(len(calls), 1, 'second read within the cache window must not re-probe')

    def test_host_profile_includes_thermal(self):
        import improvement_planner
        with patch.object(improvement_planner, '_cpu_celsius', return_value=61.0), \
             patch.object(improvement_planner, '_throttle_flags', return_value=None):
            profile = improvement_planner.host_profile('.')
        self.assertEqual(profile['thermal'], dict(celsius=61.0, throttled=None))
