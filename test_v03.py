from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import unittest
from unittest.mock import patch
from curriculum_v3 import generate,probes
from curriculum import curriculum,prompt_key
from foundation import split
from teacher_data import audit


class Release03(unittest.TestCase):
    def test_curriculum(self):
        train,valid=generate(full=True)
        self.assertGreater(len(train),20000)
        seen=set()
        for row in train+valid+split()[1]+curriculum()[1]:
            key=prompt_key(row)
            self.assertNotIn(key,seen)
            seen.add(key)
        suite=[json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines()]
        for case in list(probes())+suite:
            self.assertNotIn((case['prompt'],),seen)

    def test_import(self):
        with TemporaryDirectory() as tmp:
            raw=Path(tmp)/'source'
            output=Path(tmp)/'dest'
            raw.write_text('{"instruction":"Hi", "output":"Hey"}\n{"prompt":"hi", "response":"Hey"}\n'
                           '{"user":"Hi", "assistant":"Hello"}\nnot-json\n')
            counts=audit([raw],output)
            self.assertEqual(counts,dict(read=4,duplicate=1,conflicting_prompts=1,malformed=1,written=2))
            self.assertEqual(len(json.loads((output/'train.jsonl').read_text().splitlines()[0])['origins']),2)

    def test_hashes(self):
        manifest=json.loads(Path('releases/v0.3/manifest.json').read_text())
        for row in manifest['models']:
            data=(Path('models')/row['file']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256'])

    def test_distillation(self):
        try:
            import torch
        except ImportError:
            self.skipTest('Optional torch')
        from accelerate_grove import distillation
        x=torch.randn(1,3,5,requires_grad=True)
        labels=torch.tensor([[-100,1,2]])
        loss=distillation(x,torch.randn_like(x),labels,2.)
        loss.backward()
        self.assertEqual(x.grad[0,0].abs().sum().item(),0.)
        self.assertGreater(x.grad[0,1].abs().sum().item(),0.)

    @unittest.skipUnless(Path('grove').exists(),'Build grove first')
    def test_rolling(self):
        from worker import Worker
        results=[]
        for mode in ('0','1'):
            with patch.dict(os.environ,GROVE_ROLLING=mode,OMP_NUM_THREADS='1'):
                w=Worker('models/Grove-Micro-v0.3.grove',8)
                try:
                    results.append(w.generate('Hello',8))
                    long=w.generate('x'*400,8)
                    self.assertEqual(w.generate('Hello',8),results[-1])
                    self.assertEqual(w.generate('x'*400,8),long)
                finally:
                    w.close()
        self.assertEqual(*results)
