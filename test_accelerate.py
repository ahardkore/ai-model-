import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from foundation import split

try:
    import numpy as np
except ImportError:
    np=None


class Release(unittest.TestCase):
    def test_release(self):
        manifest=json.loads(Path('releases/v0.1/manifest.json').read_text())
        for model in manifest['models']:
            data=(Path('models')/model['file']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),model['sha256'])
            self.assertEqual(data[:8],b'GROVEC01')

    def test_split(self):
        train,val=split()
        self.assertEqual(len({json.dumps(row) for row in train+val}),len(train)+len(val))
        suite={json.loads(line)['prompt'] for line in Path('evaluation.jsonl').read_text().splitlines()}
        for row in train+val:
            self.assertNotIn(row.get('user'),suite)
            for msg in row.get('messages',[]):
                self.assertNotIn(msg['content'],suite)

    @unittest.skipUnless(np,'needs numpy')
    def test_stream(self):
        from dialogue import BYTE_VOCAB, MARKERS
        from stream_data import batches
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'chat.jsonl'
            file.write_text(json.dumps(dict(user='question',assistant='abcdefghij'))+'\n'+json.dumps(dict(user='a',assistant='z'))+'\n')
            groups=list(batches(file,BYTE_VOCAB+MARKERS,[],4,2))
            expected=list(b'abcdefghij')+[258,ord('z'),258]
            self.assertEqual([int(i) for _,labels in groups for i in labels.flat if i!=-100],expected)
            self.assertTrue(all(x.shape==y.shape and x.shape[1]<=4 for x,y in groups))

    def test_torch_export_and_accumulation(self):
        try:
            import torch
        except ImportError:
            self.skipTest('Optional PyTorch not installed')
        from accelerate_grove import Grove,epoch
        from tiny import forward
        from dialogue import BYTE_VOCAB,MARKERS
        torch.set_num_threads(1)
        torch.manual_seed(1)
        model=Grove(259,'micro')
        x=np.array([[256,50,257,8],[256,99,257,15]])
        y=np.array([[-100,-100,8,258],[-100,-100,15,-100]])
        params=model.snapshot(BYTE_VOCAB+MARKERS,[])
        ref=forward(params,x[0],heads=4)
        np.testing.assert_allclose(model(torch.tensor(x)).detach().numpy()[0],ref,atol=1e-5)
        from copy import deepcopy
        other=deepcopy(model)
        for network,source in [(model,[(x,y)]),(other,[(x[:1],y[:1]),(x[1:],y[1:])])]:
            epoch(network,iter(source),torch.device('cpu'),torch.optim.SGD(network.parameters(),lr=.01),2)
        for a,b in zip(model.parameters(),other.parameters()):
            torch.testing.assert_close(a,b)
