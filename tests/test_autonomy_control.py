"""Owner commands outrank new autonomous work; no model or Docker required."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from autonomy_control import read_control, update_control
from daily_improvement import experiment


class OwnerControls(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.source=Path(self.tmp.name)/'source';self.source.mkdir()
        (self.source/'app.py').write_text('x = 1\n')
        self.root=Path(self.tmp.name)/'state'
        self.plan={'tasks':[{'goal':'Investigate a defect','targets':['app.py']}]}
        self.now=datetime(2026,12,22,tzinfo=timezone.utc)

    def run_experiment(self,draft,test):
        return experiment(self.source,self.root,self.plan,draft,test,self.now)

    def test_pause_prevents_any_model_or_test_call(self):
        update_control(self.root,paused=True)
        draft,test=Mock(),Mock()
        report=self.run_experiment(draft,test)
        self.assertEqual(report['state'],'paused');self.assertEqual(report['stop_reason'],'owner_paused')
        draft.assert_not_called();test.assert_not_called()

    def test_pause_during_model_prevents_application_and_tests(self):
        from autonomy_store import Store
        def draft(*args):
            update_control(self.root,paused=True)
            return {'app.py':'x = 2\n'}
        drafter=Mock(side_effect=draft);drafter.model='configured'
        test=Mock(return_value={'status':0})
        report=self.run_experiment(drafter,test)
        self.assertEqual(report['state'],'paused');self.assertEqual(report['stop_reason'],'owner_paused')
        self.assertIn('owner paused',report['current_summary']['evidence'])
        self.assertEqual(test.call_count,1)
        self.assertEqual((Path(report['workspace'])/'app.py').read_text(),'x = 1\n')
        self.assertEqual((self.source/'app.py').read_text(),'x = 1\n')
        self.assertEqual(Store(self.root,readonly=True).rows('model-measurement'),[])

    def test_resume_allows_fresh_same_day_attempt(self):
        def draft(*args):
            update_control(self.root,paused=True)
            return {'app.py':'x = 2\n'}
        first=self.run_experiment(draft,Mock(return_value={'status':0}))
        update_control(self.root,paused=False)
        second=self.run_experiment(Mock(return_value={'app.py':'x = 3\n'}),Mock(return_value={'status':0}))
        self.assertEqual(second['state'],'awaiting_review')
        self.assertNotEqual(first['workspace'],second['workspace'])

    def test_direction_is_passed_as_owner_request(self):
        update_control(self.root,instruction='Focus on failed tests')
        draft=Mock(return_value={'app.py':'x = 2\n'})
        report=self.run_experiment(draft,Mock(return_value={'status':0}))
        self.assertIn('Focus on failed tests',draft.call_args.args[0])
        self.assertEqual(report['owner_instruction'],'Focus on failed tests')

    def test_corrupt_control_pauses_until_explicit_resume(self):
        self.root.mkdir();(self.root/'owner-control.json').write_text('broken')
        self.assertTrue(read_control(self.root)['paused'])
        report=self.run_experiment(Mock(),Mock())
        self.assertEqual(report['state'],'paused');self.assertEqual(report['stop_reason'],'owner_control_unavailable')
        self.assertIn('explicitly',report['message'])
        update_control(self.root,paused=False)
        self.assertFalse(read_control(self.root)['paused'])

    def test_controls_preserve_each_other(self):
        update_control(self.root,paused=True,instruction='Keep changes small')
        result=update_control(self.root,paused=False)
        self.assertEqual(result['instruction'],'Keep changes small')
        self.assertFalse(result['paused'])
        with self.assertRaises(ValueError):update_control(self.root,instruction='x'*1501)
