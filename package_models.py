"""Package the three experimental native models with checksums and raw evaluations."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
from foundation import split
from hardware import report
from lab import evaluate


def validation_cases(records=None):
    cases=[]
    for row in (split()[1] if records is None else records):
        if 'messages' in row:
            a,b,c,d=row['messages']
            cases.append(dict(category='context',history=[[a['content'],b['content']]],prompt=c['content'],accept=[d['content']]))
        else:
            cases.append(dict(category='single',prompt=row['user'],accept=[row['assistant']]))
    return cases


def package(source,root,version='v0.1'):
    output=root/'releases'/version
    models=root/'models'
    output.mkdir(exist_ok=True,parents=True)
    models.mkdir(exist_ok=True,parents=True)
    suite=[json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines() if line]
    manifest=dict(device=report(),models=[])
    for preset in ('nano','micro','lite'):
        run=source/('grove-'+preset)
        path=models/f'Grove-{preset.title()}-{version}.grove'
        with path.open('xb') as dest, (run/'model.grove').open('rb') as src:
            shutil.copyfileobj(src,dest)
        training=json.loads((run/'training.json').read_text())
        for field in ('train','validation','output'):
            training['config'][field]=Path(training['config'][field]).name
        scores={name:evaluate(path,cases) for name,cases in [('validation',validation_cases()),('lab',suite)]}
        if version=='v0.2':
            from curriculum import curriculum
            scores['selection']=evaluate(path,validation_cases(curriculum()[1]))
        for result in scores.values():
            result['model']=path.name
        (output/(preset+'.json')).write_text(json.dumps(dict(training=training,**scores),indent=2,ensure_ascii=False)+'\n')
        item=dict(file=path.name,bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  parameters=training['parameters'],best_epoch=training['best_epoch'],
                  loss=training['history'][training['best_epoch']-1]['validation'],
                  validation_correct=scores['validation']['passed'],lab_correct=scores['lab']['passed'])
        if 'selection' in scores:
            item['selection_correct']=scores['selection']['passed']
        manifest['models'].append(item)
        print(item)
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--version',choices=['v0.1','v0.2'],default='v0.1')
    args=parser.parse_args()
    package(args.source,args.destination,args.version)
