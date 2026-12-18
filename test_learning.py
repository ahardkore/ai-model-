import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from knowledge import correction
from feedback import export
try:
    import numpy as np
except ImportError:
    np = None


class Learning(unittest.TestCase):
    def test_feedback(self):
        with TemporaryDirectory() as root:
            db = Path(root)/'facts.db'
            out = Path(root)/'answers.jsonl'
            correction(db,'one','/teach greeting = Hello')
            correction(db,'two','/teach greeting = Bye')
            self.assertEqual(export(db,'one',out),1)
            self.assertNotIn('Bye',out.read_text())

    @unittest.skipUnless(np,'requires numpy')
    def test_transfer(self):
        from learning import expand
        from tiny import train, quantize, load_model
        from compare import compare
        with TemporaryDirectory() as root:
            base,best,state = [Path(root)/name for name in ('base.npz','best.npz','state.npz')]
            original = train('abcabcabcabcabcabc',3,heads=2,kv_heads=1,modern=True,rope=True,merges=2)
            np.savez(base, **quantize(original))
            old = load_model(base)
            text = 'abcñabcñabcñ'
            w, chars, pairs, data, heads = expand(old,text,np.random.default_rng(42))
            self.assertEqual(''.join(chars[i] for i in data),text)
            for i,c in enumerate(old['chars']):
                np.testing.assert_array_equal(w['E'][chars.index(c)],old['E'][i])
                np.testing.assert_array_equal(w['O'][:,chars.index(c)],old['O'][:,i])
            for i,(a,b) in enumerate(pairs):
                self.assertEqual(chars[a]+chars[b],chars[i-len(pairs)])
            train(text,2,base=base,checkpoint=state,validation='abcñabc',best=best)
            resumed = train(text,2,base=base,checkpoint=state,resume=True)
            for key,value in train(text,4,base=base).items():
                np.testing.assert_array_equal(resumed[key],value)
            self.assertTrue(np.isfinite(compare([best],text)[0]['loss']))
