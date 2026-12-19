"""Train reading specialists, mine practice misses, then score all snapshots on unseen pairs."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import numpy as np
from tiny import train
from convert import export
from lab import evaluate
from hardware import report
from passage05 import splits

PRESETS={'Pocket':(32,2),'Reader':(64,3)}


def cases(rows):
    return [dict(prompt=r['user'],accept=[r['assistant']],category=r['category']) for r in rows]


def snapshot(folder,rows,width,layers,steps,base=None):
    folder.mkdir()
    text='\n'.join(json.dumps(r) for r in rows)
    weights=train(text,steps,width=width,heads=4,context=96,layers=layers,byte=True,chat=True,
                  modern=True,rope=True,clip=1.,aligned=True,base=base,learning_rate=.0005 if base else .002)
    np.savez(folder/'weights.npz',**weights)
    model=folder/'model.grove'
    with model.open('xb') as stream:
        export(folder/'weights.npz',stream)
    return model


def score(model,rows):
    result=evaluate(model,cases(rows),length=12)
    result['model']=model.name
    return result


def release(work,root,steps=6000,review=1000):
    work.mkdir(parents=True)
    models=root/'models'
    models.mkdir(parents=True,exist_ok=True)
    out=root/'releases/v0.5'
    out.mkdir(parents=True)
    data,practice,test=splits()
    anchors=random.Random(1).sample(data,80)
    manifest=dict(device=report(),steps=steps,review=review,train=len(data),practice=len(practice),test=len(test),models=[])
    for name,(width,layers) in PRESETS.items():
        initial=snapshot(work/name,data,width,layers,steps)
        trial=score(initial,practice)
        missed=[r for r,result in zip(practice,trial['results']) if not result['passed']]
        # Keep all training examples in replay. No evaluation rows enter the update.
        replay=data+missed*4
        final=snapshot(work/(name+'-review'),replay,width,layers,review,initial.with_name('weights.npz'))
        final_practice=score(final,practice)
        chosen=final if final_practice['passed']>trial['passed'] else initial
        dest=models/f'Grove-{name}-v0.5.grove'
        with dest.open('xb') as f:
            f.write(chosen.read_bytes())
        results={}
        for stage,model,pr in [('initial',initial,trial),('review',final,final_practice)]:
            results[stage]=dict(practice=pr,anchors=score(model,anchors),test=score(model,test))
        (out/(name+'.json')).write_text(json.dumps(results,indent=2)+'\n')
        info=dict(file=dest.name,width=width,layers=layers,bytes=dest.stat().st_size,
                  sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),selected='review' if chosen==final else 'initial',
                  scores={s:{k:v['passed'] for k,v in sets.items()} for s,sets in results.items()})
        print(info,flush=True)
        manifest['models'].append(info)
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    release(args.work,args.destination)
