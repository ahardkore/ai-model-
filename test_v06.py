import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import books
from assistant import Assistant
try:
    import numpy as np
except ImportError:
    np=None


@unittest.skipUnless(np is not None,'requires NumPy')
class Reading06(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'example.txt'
        self.db=self.path.with_suffix('.db')
        self.text='The experiment was conducted by Ada Lovelace in 1843.'
        self.path.write_text(self.text)
        books.learn(self.db,'main',self.path)

    def test_multiword(self):
        from extract06 import select,respond
        self.assertEqual(select(self.text,'Who conducted the experiment?')[0],'Ada Lovelace')
        self.assertIn('Use /extract',respond('missing separator'))
        self.assertEqual(select('The workshop moved to New York City in 2018.','Where did the workshop move?')[0],'New York City')

    def test_scoped_library(self):
        bot=Assistant(dict(profiles={'Default':''},index=False),self.db)
        for command in ['/findanswer 1 Who conducted the experiment?', '/quiz 1']:
            self.assertIn('Ada Lovelace',bot.ask(command,'main','Local tools','Default')[1])
            self.assertNotIn('Ada Lovelace',bot.ask(command,'other','Local tools','Default')[1])
        route,answer=bot.ask('/extract19 '+self.text+' | Who conducted the experiment?','other','Local tools','Default')
        self.assertEqual(route,'Extract v0.19')
        self.assertTrue(answer.startswith('Ada Lovelace'))

    def test_span_boundaries(self):
        from extract06 import decode
        x=np.array([[1,9],[8,1],[1,8]])
        self.assertEqual(decode(x),(1,2))
        self.assertEqual(decode(x,1),(0,0))

    def test_metrics(self):
        from train06 import metrics
        self.assertEqual(metrics('The red fox.','red fox'),(1,1))
        self.assertAlmostEqual(metrics('red','red fox')[1],2/3)

    def test_release(self):
        from extract06 import MODEL
        out=Path('releases/v0.6')
        report=json.loads((out/'scores.json').read_text())
        self.assertEqual(hashlib.sha256(MODEL.read_bytes()).hexdigest(),report['sha256'][MODEL.name])
        ids=[]
        for name in ['v05','initial','review']:
            data=json.loads((out/(name+'.json')).read_text())
            ids.append({r['id'] for r in data})
            self.assertEqual(sum(r['em'] for r in data),report[name]['exact'])
        self.assertEqual(len(ids[0]),1000)
        self.assertEqual(ids[0],ids[1])
        self.assertEqual(ids[1],ids[2])
