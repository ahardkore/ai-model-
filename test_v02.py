import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from curriculum import curriculum, prompt_key
from foundation import split
from hybrid import evidence
from natural import route


class ExperimentalRelease(unittest.TestCase):
    def test_splits(self):
        train,validation=curriculum()
        keys=[prompt_key(row) for row in train+validation+split()[1]]
        self.assertEqual(len(keys),len(set(keys)))
        test={json.loads(line)['prompt'] for line in Path('evaluation.jsonl').read_text().splitlines()}
        self.assertFalse(test.intersection(q for key in keys for q in key))

    def test_artifacts(self):
        manifest=json.loads(Path('releases/v0.2/manifest.json').read_text())
        for row in manifest['models']:
            model=Path('models')/row['file']
            self.assertEqual(hashlib.sha256(model.read_bytes()).hexdigest(),row['sha256'])

    def test_routes(self):
        self.assertEqual(route('32 × 4 =',[],{})[0],['/calc 32 * 4'])
        self.assertEqual(route('Reverse Finch',[],{})[0],['/reverse Finch'])
        self.assertEqual(route('Uppercase fox',[],{})[0],['/upper fox'])
        self.assertEqual(evidence([('a','Older notes. A fan cools the board.')],'fan board').splitlines()[0],
                         '[a] A fan cools the board.')

    def test_resume(self):
        try:
            import torch
        except ImportError:
            self.skipTest('optional training backend')
        import accelerate_grove as trainer
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            train,val=curriculum()
            for name,data in [('train',train[:4]),('val',val[:2])]:
                (root/name).write_text('\n'.join(map(json.dumps,data)))
            args=argparse.Namespace(train=root/'train',validation=root/'val',output=root/'full',preset='nano',
                seed=42,batch=2,threads=1,device='cpu',amp=False,epochs=3,lr=.002,dropout=.1,tie=True,
                decay=True,patience=0,checkpoint=True,resume=False,merges=2,accumulate=1,buffer=4)
            trainer.run(args)
            args.output=root/'partial'
            original=trainer.epoch
            calls=0
            def interrupt(*a,**kw):
                nonlocal calls
                calls+=1
                if calls==3:
                    raise InterruptedError
                return original(*a,**kw)
            with patch.object(trainer,'epoch',interrupt),self.assertRaises(InterruptedError):
                trainer.run(args)
            args.resume=True
            trainer.run(args)
            def state(name):
                return torch.load(root/name/'state.pt',weights_only=True)
            self.assertEqual(state('full')['log'],state('partial')['log'])
            self.assertEqual((root/'full/model.grove').read_bytes(),(root/'partial/model.grove').read_bytes())
