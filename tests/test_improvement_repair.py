"""Closed-loop repairs, interrupted jobs and cgroup-aware capacity."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from daily_improvement import experiment, validate_plan
from improvement_planner import memory_capacity


class Repairs(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'source';self.source.mkdir()
        (self.source/'app.py').write_text('value = 1\n')
        (self.source/'test_app.py').write_text('# fixed reference\n')
        self.root=Path(self.tmp.name)/'runs'
        self.plan={'max_attempts':2,'tasks':[{'goal':'Correct a reproducible issue',
                   'targets':['app.py'],'references':['test_app.py']}]}
        self.now=datetime(2026,12,22,tzinfo=timezone.utc)

    def run_experiment(self,draft,test):
        return experiment(self.source,self.root,self.plan,draft,test,now=self.now)

    def test_failure_drives_repair_and_diff_is_against_original(self):
        draft=Mock(side_effect=[{'app.py':'value = 2\n'},{'app.py':'value = 3\n'}])
        test=Mock(side_effect=[{'status':0},{'status':1,'output':'expected 3'}, {'status':0}])
        report=self.run_experiment(draft,test)
        self.assertEqual(report['state'],'awaiting_review')
        self.assertEqual(len(report['attempts']),2)
        self.assertIn('expected 3',draft.call_args.args[0])
        self.assertEqual(draft.call_args.args[1],{'app.py':'value = 2\n'})
        diff=Path(report['diff']).read_text()
        self.assertIn('-value = 1',diff);self.assertIn('+value = 3',diff)
        self.assertNotIn('+value = 2',diff)
        self.assertEqual((self.source/'app.py').read_text(),'value = 1\n')
        self.assertEqual((Path(report['workspace'])/'test_app.py').read_text(),'# fixed reference\n')

    def test_no_repair_when_first_candidate_passes(self):
        draft=Mock(return_value={'app.py':'value = 2\n'})
        test=Mock(return_value={'status':0})
        report=self.run_experiment(draft,test)
        self.assertEqual(draft.call_count,1)
        self.assertEqual(len(report['attempts']),1)

    def test_attempt_budget_stops_repeated_failures(self):
        draft=Mock(side_effect=[{'app.py':'value = 2\n'},{'app.py':'value = 3\n'}])
        report=self.run_experiment(draft,Mock(return_value={'status':1,'output':'failed'}))
        self.assertEqual(report['state'],'tests_failed')
        self.assertEqual(draft.call_count,2)

    def test_unchanged_repair_does_not_retest(self):
        draft=Mock(return_value={'app.py':'value = 2\n'})
        test=Mock(return_value={'status':1})
        report=self.run_experiment(draft,test)
        self.assertIn('unchanged',report['repair_note'])
        self.assertEqual(report['decision']['reason'],'unchanged_repair')
        self.assertEqual(test.call_count,2)

    def test_reverting_to_baseline_is_no_change(self):
        draft=Mock(side_effect=[{'app.py':'value = 2\n'},{'app.py':'value = 1\n'}])
        test=Mock(side_effect=[{'status':0},{'status':1},{'status':0}])
        report=self.run_experiment(draft,test)
        self.assertEqual(report['state'],'no_change')
        self.assertEqual(report['changed'],[])

    def test_invalid_repair_preserves_first_attempt_evidence(self):
        draft=Mock(side_effect=[{'app.py':'value = 2\n'},{'app.py':'return 1'}])
        report=self.run_experiment(draft,Mock(return_value={'status':1}))
        self.assertEqual(report['state'],'error')
        self.assertEqual(len(report['attempts']),1)
        self.assertIn('+value = 2',Path(report['workspace']).parent.joinpath('changes.diff').read_text())

    def test_interrupted_run_can_retry_same_day(self):
        first=self.run_experiment(Mock(return_value={'app.py':'value = 2\n'}),Mock(return_value={'status':0}))
        first['state']='running'
        (self.root/'latest.json').write_text(json.dumps(first))
        previous=Path(first['workspace']).parent/'report.json'
        previous.write_text(json.dumps(first))
        second=self.run_experiment(Mock(return_value={'app.py':'value = 3\n'}),Mock(return_value={'status':0}))
        self.assertNotEqual(second['workspace'],first['workspace'])
        self.assertEqual(json.loads(previous.read_text())['state'],'interrupted')

    def test_corrupt_latest_does_not_disable_future_runs(self):
        self.root.mkdir();(self.root/'latest.json').write_text('broken')
        report=self.run_experiment(Mock(return_value={'app.py':'value = 2\n'}),Mock(return_value={'status':0}))
        self.assertEqual(report['state'],'awaiting_review')

    def test_attempt_settings(self):
        for value in (0,4,True,'2'):
            with self.assertRaises(ValueError):
                validate_plan(dict(self.plan,max_attempts=value))


class Capacity(unittest.TestCase):
    def test_finite_cgroup_limit_and_usage(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'memory.max').write_text('1000');(root/'memory.current').write_text('800')
            result=memory_capacity(8000,4000,root)
            self.assertEqual(result['memory_total_bytes'],1000)
            self.assertEqual(result['memory_available_bytes'],200)
            (root/'memory.current').write_text('1100')
            self.assertEqual(memory_capacity(8000,4000,root)['memory_available_bytes'],0)

    def test_unlimited_or_unreadable_falls_back_to_host(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            for raw in ('max','invalid'):
                (root/'memory.max').write_text(raw)
                result=memory_capacity(8000,4000,root)
                self.assertEqual(result['memory_available_bytes'],4000)
                self.assertIsNone(result['cgroup_memory_limit_bytes'])
