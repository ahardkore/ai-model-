import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from prepare import prepare
from studio import Studio


class Deployment(unittest.TestCase):
    def test_prepare(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root/'raw'
            source.mkdir()
            (source/'text.md').write_text('abc\n\ncba\n\nabc\n\nbca')
            (source/'chat.jsonl').write_text('{"user":"a","assistant":"b"}')
            report = prepare(source,root/'out')
            self.assertEqual(report['duplicates'],1)
            train = (root/'out/train.txt').read_text()
            valid = (root/'out/validation.txt').read_text()
            self.assertIn('User: a\nPi: b',train)
            self.assertLessEqual(set(valid),set(train))
            self.assertNotIn(valid.strip(),train)

    def test_validation(self):
        if importlib.util.find_spec('numpy') is None:
            self.skipTest('needs numpy')
        with TemporaryDirectory() as folder:
            studio = Studio(folder, dict(models={},profiles={}))
            studio.action(dict(action='train', content='abcabc', validation='cba', width=8,
                               heads=2, layers=1, context=4, merges=0, steps=3))
            self.assertEqual(studio.job.wait(timeout=15),0)
            self.assertEqual([p[0] for p in studio.status()['validation']], [1,3])
