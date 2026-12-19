import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from passage05 import splits,augment


class PassageLearning(unittest.TestCase):
    def test_disjoint(self):
        seen=set()
        for rows in splits():
            keys={r['evidence'] for r in rows}
            self.assertFalse(keys & seen)
            self.assertEqual(len({r['user'] for r in rows}),len(rows))
            seen.update(keys)
            for r in rows:
                self.assertIn(r['assistant'],r['evidence'])

    def test_variants(self):
        row=dict(user='Who built X?',assistant='Ada',evidence='Ada built X.')
        generated=list(augment(row))
        self.assertIn('Ada built X. Who constructed X?',[r['user'] for r in generated])
        self.assertTrue(all(r['assistant']=='Ada' for r in generated))

    def test_consolidation(self):
        try:
            from consolidate import consolidate
        except ImportError:
            self.skipTest('NumPy required')
        import books
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            db=root/'learn.db'
            books.learn(db,'session',Path('reading_example.txt'))
            out=consolidate(db,'session',root,steps=1,passages=True)
            self.assertIn('Mira built Solis in 2018. Who constructed Solis?',(out/'examples.jsonl').read_text())

    def test_release(self):
        manifest=json.loads(Path('releases/v0.5/manifest.json').read_text())
        for model in manifest['models']:
            path=Path('models')/model['file']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),model['sha256'])

    def test_selector(self):
        try:
            from span_reader import respond
        except ImportError:
            self.skipTest('NumPy required')
        for pair in [('red','blue'),('blue','red')]:
            result=respond(f'A is {pair[0]}. B is {pair[1]}. | Color of B?')
            self.assertTrue(result.startswith(pair[1]+' — '))
