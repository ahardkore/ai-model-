import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tools import invoke
from memory import history
from studio import Studio


class Tools(unittest.TestCase):
    def test_commands(self):
        with TemporaryDirectory() as folder:
            db = Path(folder)/'data.db'
            def ask(text, session='a'):
                return invoke(db,session,text,{})[1]
            self.assertEqual(ask('/tool {"name":"calc","argument":"2**3+1"}'),'9')
            with self.assertRaises(ValueError):
                ask('/calc print(1)')
            ask('/plan install | test')
            self.assertIn('test',ask('/tasks'))
            self.assertNotIn('test',ask('/tasks','b'))
            self.assertEqual(ask('/done 1'),'Completed.')
            ask('/note test = sample')
            self.assertEqual(ask('/read test'),'sample')
            ask('/remind 2001-01-01 12:00 check')
            self.assertIn('DUE',ask('/agenda'))
            history(db,'a',clear=True)
            self.assertEqual(ask('/activity'),'No prior activity.')
            self.assertEqual(ask('/tasks'),'Nothing pending.')

    def test_studio_transfer(self):
        if importlib.util.find_spec('numpy') is None:
            self.skipTest('requires numpy')
        with TemporaryDirectory() as folder:
            studio = Studio(folder,dict(models={},profiles={}))
            req = dict(action='train',steps=3,width=8,heads=2,context=4,layers=1,merges=0,content='abcabc',validation='cba')
            def run():
                studio.action(req)
                self.assertEqual(studio.job.wait(timeout=10),0)
                return studio.status()
            first = run()
            base = next(v for v in first['versions'] if v.endswith('-best'))
            req.update(parent=base,content='abczabc')
            next_run = run()
            name = studio.output.stem
            self.assertEqual(next_run['records'][name]['parent'],base)
            results = studio.compare(dict(names=[base,name],reference='abc'))
            self.assertEqual(len(results),2)
