"""Study UTF-8 passages and train a separate neural snapshot from generated examples."""
import argparse
import json
from pathlib import Path
import numpy as np
from reader import study,examples
from tiny import train
from convert import export
from lab import evaluate


def build(db,session,output,steps,base=None,rows=None):
    if rows is None:
        rows=list(examples(db,session))
    if not rows:
        raise ValueError('No extractable training pairs yet. Study a passage first.')
    output.mkdir(parents=True,exist_ok=False)
    corpus=''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows)
    (output/'examples.jsonl').write_text(corpus,encoding='utf8')
    # Random training windows otherwise rarely see the first and last exchanges.
    repeats=max(2,512//len(corpus)+1)
    weights=train(corpus*repeats,steps,width=48,heads=4,context=96,chat=True,byte=True,modern=True,
                  rope=True,clip=1.,base=base,learning_rate=.0005 if base else .003)
    archive=output/'reader.npz'
    np.savez(archive,**weights)
    with (output/'reader.grove').open('xb') as stream:
        export(archive,stream)
    cases=[dict(prompt=row['user'],accept=[row['assistant']],category='training recall') for row in rows]
    scores=evaluate(archive,cases)
    (output/'recall.json').write_text(json.dumps(scores,indent=2)+'\n')
    print(f"Neural training recall (not held out): {scores['passed']}/{len(cases)}")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('documents',type=Path,nargs='*')
    parser.add_argument('--db',type=Path,default=Path('assistant.db'))
    parser.add_argument('--session',default='default')
    parser.add_argument('--steps',type=int,default=1200)
    parser.add_argument('--base',type=Path)
    args=parser.parse_args()
    for path in args.documents:
        print(study(args.db,args.session,path.read_text(encoding='utf8'),path.name))
    build(args.db,args.session,args.output,args.steps,args.base)
