"""Evidence-based selection tests. No real model, Docker, or network."""
from datetime import datetime, timedelta, timezone
import json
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
        self.assertIn('Prior experiment evidence',draft.call_args.args[0])
        self.assertTrue((self.root/'backlog.json').exists())
        self.assertEqual((self.source/'a.py').read_text(),'x = 1\n')
        self.assertEqual(second['comparison']['outcome'],'both_pass_no_correctness_improvement_established')
        self.assertEqual(json.loads((self.root/'backlog.json').read_text())['tasks'][0]['prior_attempts'],1)

    def test_host_profile_has_real_capacity_snapshot(self):
        profile=host_profile(self.source)
        self.assertGreaterEqual(profile['cpus'],1)
        self.assertGreater(profile['disk_free_bytes'],0)
