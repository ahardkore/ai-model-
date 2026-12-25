"""Versioned capability benchmarks and explicit baseline comparisons."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from autonomy_store import Store
from growth_benchmark import DETERMINISTIC, MODEL, compare, key, record, run, status


class GrowthBenchmark(unittest.TestCase):
    def test_deterministic_suite_is_offline_and_covers_capabilities(self):
        with patch('urllib.request.urlopen',side_effect=AssertionError('network disabled')):
            report=run()
        self.assertEqual(report['suite'],DETERMINISTIC)
        self.assertEqual(report['passed'],20);self.assertEqual(report['failed'],0)
        self.assertEqual(len({row['id'] for row in report['cases']}),20)
        self.assertTrue({'tools','logic','retrieval','chat','memory','coding'} <= {row['category'] for row in report['cases']})
        self.assertIn('no model quality score',report['scope'])

    def test_model_probes_are_explicit_bounded_and_case_sensitive_where_requested(self):
        calls=[]
        answers={'model-arithmetic':'42','model-capital':'Paris','model-python':'def','model-instruction':'ready'}
        def completion(prompt,policy,budget):
            calls.append((prompt,policy,budget))
            return answers[('model-arithmetic' if '6 times' in prompt else 'model-capital' if 'France' in prompt
                            else 'model-python' if 'keyword' in prompt else 'model-instruction')]
        report=run('configured model',completion)
        self.assertEqual(report['suite'],MODEL);self.assertEqual(report['passed'],3);self.assertEqual(report['failed'],1)
        self.assertEqual([row['status'] for row in report['cases']],['pass','pass','pass','fail'])
        self.assertTrue(all(budget==64 and 'only' in policy for _,policy,budget in calls))
        answers['model-instruction']='READY!'
        self.assertEqual(run('configured model',completion)['cases'][-1]['status'],'fail')
        with self.assertRaisesRegex(ValueError,'callback'):run('configured model')

    def test_assistant_commands_work_outside_checkout_and_cluster_state_is_absolute(self):
        from growth_benchmark import _configured
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            external=Path(folder);settings=external/'settings.json'
            settings.write_text(json.dumps({'models':{'Remote':'cluster:tag'}}))
            state=external/'state';state.mkdir()
            bot,location=_configured('Remote',settings,state)
            self.assertEqual(location,'cluster:tag');self.assertEqual(bot.cfg['cluster_state'],str(state.resolve()))
            result=subprocess.run([sys.executable,'-B','-c','from assistant import Assistant; assert Assistant({"models":{},"profiles":{}},"unused.db").commands'],
                cwd=external,env=dict(os.environ,PYTHONPATH=str(root),PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1'),capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_model_errors_are_sanitized(self):
        def completion(*args):raise ValueError('token=private-secret')
        report=run('model',completion)
        self.assertEqual(report['failed'],4)
        self.assertNotIn('private-secret',json.dumps(report))
        self.assertTrue(all(row['error']=='Model call failed; inspect the configured provider locally.' for row in report['cases']))

    def test_baseline_is_explicit_and_regressions_are_not_hidden(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            baseline=run();self.assertIsNone(record(root,baseline,baseline=True))
            current=json.loads(json.dumps(baseline));current['cases'][0]['status']='fail';current['passed']-=1;current['failed']+=1
            result=record(root,current)
            self.assertEqual(result['regressions'],['arithmetic']);self.assertEqual(result['passed_delta'],-1)
            self.assertEqual(Store(root,readonly=True).get('growth-baseline',DETERMINISTIC)['passed'],20)
            self.assertEqual(Store(root,readonly=True).get('growth-latest',DETERMINISTIC)['passed'],19)
            with self.assertRaisesRegex(ValueError,'cannot replace'):record(root,current,baseline=True)
            summary=status(root)
            self.assertEqual(summary['deterministic']['comparison']['regressions'],['arithmetic'])
            self.assertNotIn('cases',summary['deterministic'])

    def test_models_are_isolated_and_suite_changes_are_incomparable(self):
        a=run('A',lambda *args:'42');b=run('B',lambda *args:'42')
        self.assertNotEqual(key(a),key(b))
        self.assertFalse(compare(a,b)['comparable'])
        changed=json.loads(json.dumps(a));changed['suite']='another-suite'
        self.assertFalse(compare(a,changed)['comparable'])
        with TemporaryDirectory() as folder:
            self.assertEqual(status(folder),{'deterministic':None,'models':[]})
            self.assertFalse((Path(folder)/'autonomy.sqlite3').exists())
            record(folder,a)
            self.assertEqual(status(folder)['models'][0]['model'],'A')
            self.assertNotIn('cases',status(folder)['models'][0])


if __name__=='__main__':unittest.main()
