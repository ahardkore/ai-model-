"""One-shot, repeatable session training with immutable snapshots and bounded replay."""
import argparse
import hashlib
import json
from pathlib import Path
import random
from tempfile import TemporaryFile
import books
from self_train import build
from passage05 import augment


def consolidate(db,session,root,steps=1200,limit=1000,passages=False):
    if limit<1 or steps<1:
        raise ValueError('Use positive steps and replay size')
    scope=hashlib.sha256(session.encode()).hexdigest()[:16]
    folder=root/scope
    folder.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha256(f'{steps}:{limit}'.encode())
    if passages:
        digest.update(b'passage-v1')
    rows=[]
    rng=random.Random(80)
    with TemporaryFile(mode='w+',encoding='utf8') as stream:
        books.export(db,session,stream)
        stream.seek(0)
        records=(json.loads(line) for line in stream)
        if passages:
            records=(item for row in records for item in augment(row))
        for i,row in enumerate(records):
            digest.update((json.dumps(row)+'\n').encode())
            if i<limit:
                rows.append(row)
            else:
                j=rng.randrange(i+1)
                if j<limit:
                    rows[j]=row
    if not rows:
        raise ValueError('No book examples available')
    output=folder/digest.hexdigest()[:20]
    if (output/'recall.json').is_file():
        print('Existing snapshot:',output)
        return output
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/'train'
        build(db,session,stage,steps,rows=rows)
        stage.rename(output)
    print('New snapshot:',output)
    return output


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=Path('assistant.db'))
    p.add_argument('--session',default='default')
    p.add_argument('--root',type=Path,default=Path('grove-data/consolidated'))
    p.add_argument('--steps',type=int,default=1200)
    p.add_argument('--limit',type=int,default=1000)
    p.add_argument('--passages',action='store_true',help='Include alternative questions and evidence-conditioned prompts')
    args=p.parse_args()
    consolidate(**vars(args))
