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
