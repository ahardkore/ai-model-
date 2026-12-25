"""Briefings distinguish evidence, attempts, and human approval."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from autonomy_briefing import briefing, search, scheduler_status


class Briefing(unittest.TestCase):
    def test_memory_search_progress_and_approval_are_bounded_summaries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for index, state in enumerate(('tests_failed', 'awaiting_review')):
                folder = root/('2026-12-22-'+str(index))
                folder.mkdir()
                (folder/'report.json').write_text(json.dumps(dict(
                    day='2026-12-22', started='2026-12-22T0'+str(index)+':00:00Z',
                    state=state, owner_goal='goal-one', goal='Correct numeric ranges',
                    changed=['a.py'], baseline_seconds=2, candidate_total_seconds=3,
                    private_prompt='must not be exposed', deployment='requires human approval')))
            rows = search(root, 'NUMERIC awaiting_review')
            self.assertEqual(len(rows), 1)
            self.assertNotIn('private_prompt', rows[0])
            result = briefing(root, '2026-12-22')
            self.assertEqual(result['experiments'], 2)
            self.assertEqual(result['goals']['goal-one']['attempts'], 2)
            self.assertEqual(result['goals']['goal-one']['latest_state'], 'awaiting_review')
            self.assertEqual(result['recorded_test_seconds'], 10)
            self.assertEqual(len(result['pending_review']), 1)
            self.assertIn('do not establish goal completion', result['evidence_note'])
            self.assertEqual(scheduler_status(root)['state'], 'not_started')
            (root/'idle-scheduler.json').write_text('[]')
            self.assertEqual(scheduler_status(root)['state'], 'unavailable')

    def test_scheduler_exposes_bounded_failure_and_recovery_details(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            data=dict(state='launch_failed',runs=1,message='x'*400,last_launch_error='y'*400,retry_after=123,
                      budget_invalid=False,secret='omit')
            (root/'idle-scheduler.json').write_text(json.dumps(data))
            status=scheduler_status(root)
            self.assertEqual(len(status['message']),300)
            self.assertEqual(len(status['last_launch_error']),300)
            self.assertEqual(status['retry_after'],123)
            self.assertFalse(status['budget_invalid'])
            self.assertNotIn('secret',status)
            (root/'idle-scheduler.json').write_text(json.dumps(dict(state='running',runs=True,retry_after=float('nan'),budget_invalid='yes')))
            status=scheduler_status(root)
            self.assertEqual(status,dict(state='running'))

    def test_briefing_uses_experiment_id_for_owner_review_and_counts_changed_candidates(self):
        from autonomy_store import Store
        with TemporaryDirectory() as directory:
            root=Path(directory);identifier='2026-12-22-abc'
            folder=root/identifier;folder.mkdir()
            (folder/'report.json').write_text(json.dumps(dict(day='2026-12-22',started='2026-12-22T01:00:00Z',
                experiment_id=identifier,owner_goal='goal',state='review_changes_requested',changed=['a.py'])))
            self.assertEqual(briefing(root,'2026-12-22')['goals']['goal']['candidates'],1)
            self.assertEqual(briefing(root,'2026-12-22')['pending_review'][0]['experiment_id'],identifier)
            Store(root).put('owner-review',identifier,dict(decision='unknown'))
            self.assertEqual(len(briefing(root,'2026-12-22')['pending_review']),1)
            Store(root).put('owner-review',identifier,dict(decision='rejected'))
            self.assertEqual(briefing(root,'2026-12-22')['goals']['goal']['candidates'],0)
            self.assertEqual(briefing(root,'2026-12-22')['pending_review'],[])

    def test_idle_yields_are_searchable_and_counted_separately_from_owner_pauses(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            for index,report in enumerate((dict(state='yielded',stop_reason='waiting_for_idle',message='Idle work yielded to dashboard activity.'),
                                           dict(state='paused',error='Idle work yielded because inactivity could not be confirmed.'),
                                           dict(state='paused',stop_reason='owner_paused'))):
                folder=root/('2026-12-22-'+str(index));folder.mkdir()
                (folder/'report.json').write_text(json.dumps(dict(report,day='2026-12-22',owner_goal='goal',goal='Investigate a scope')))
            self.assertEqual(briefing(root,'2026-12-22')['outcomes'],{'yielded':2,'paused':1})
            rows=search(root,'dashboard activity')
            self.assertEqual(len(rows),1);self.assertEqual(rows[0]['stop_reason'],'waiting_for_idle')
            self.assertEqual(search(root,'idle_conditions')[0]['state'],'yielded')

    def test_backlog_model_and_limit_diagnostics_are_bounded(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'backlog.json').write_text(json.dumps({'tasks':[dict(task_id='one',task_kind='coding',model='x'*250,model_error='y'*400,secret='omit'),
                                                                  dict(task_id='two',model=[],model_error=3)]}))
            priorities=briefing(root,'2026-12-22')['next_priorities']
            self.assertEqual(priorities[0]['task_kind'],'coding')
            self.assertEqual(len(priorities[0]['model']),200);self.assertEqual(len(priorities[0]['model_error']),300)
            self.assertNotIn('secret',priorities[0]);self.assertNotIn('model',priorities[1]);self.assertNotIn('model_error',priorities[1])

    def test_invalid_queries_are_rejected(self):
        with self.assertRaises(ValueError):
            search('.', 'x'*201)
        with self.assertRaises(ValueError):
            search('.', limit=True)
