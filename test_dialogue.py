import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
try:
    import numpy as np
except ImportError:
    np=None


@unittest.skipUnless(np,'requires numpy')
class Dialogue(unittest.TestCase):
    def test_bytes(self):
        from language import fit,encode
        from dialogue import decode
        vocab,pairs,_ = fit('tea tea tea',2,byte=True)
        text='茶 😀 café\x00'
        ids=encode(text,vocab,pairs)
        self.assertEqual(decode([vocab[i] for i in ids],vocab),text)

    def test_response(self):
        from dialogue import format_records,response_mask
        from language import fit
        from tiny import initialize,forward
        data=format_records('{"user":"ab","assistant":"x"}')
        vocab,_,ids=fit(data,0,chat=True)
        mask=response_mask(ids)[1:]
        self.assertEqual(mask.tolist(),[False,False,False,True,True])
        w=initialize(vocab,4,8,np.random.default_rng(0))
        loss,grad=forward(w,ids[:-1],ids[1:],mask=mask)
        alt=ids[1:].copy()
        alt[~mask]=0
        other,d=forward(w,ids[:-1],alt,mask=mask)
        self.assertEqual(loss,other)
        np.testing.assert_array_equal(d['O'],grad['O'])

    def test_ground(self):
        from knowledge import rebuild,search
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            root=Path(folder)
            index=root/'kb.db'
            (root/'guide.md').write_text('Cool the battery using a fan.\n\nKeep the motor dry.')
            rebuild(root,index,True)
            self.assertIn('fan',search(index,'battery')[0][1])
            bot=Assistant(dict(index=index,profiles={'Default':''}),root/'chat.db')
            self.assertIn('[guide.md]',bot.ask('/ground battery','test','Local tools','Default')[1])
            rebuild(root,index)
            self.assertEqual(len(search(index,'motor')),1)

    def test_lab(self):
        from tiny import train
        from lab import evaluate
        with TemporaryDirectory() as folder:
            path=Path(folder)/'model.npz'
            np.savez(path,**train('aaaaaa',2))
            result=evaluate(path,[dict(prompt='a',accept=['aaaa'],category='simple')],4)
            self.assertEqual(result['passed'],1)
