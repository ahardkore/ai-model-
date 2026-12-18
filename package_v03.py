"""Package v0.3 plus side-by-side model-only results on frozen prompts."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from curriculum import curriculum
from curriculum_v3 import generate,probes
from hardware import report
from lab import evaluate
from lab_hybrid import run as hybrid
from package_models import validation_cases


def write(path,data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf8')


def package(source,root):
    output=root/'releases/v0.3'
    models=root/'models'
    output.mkdir(exist_ok=False,parents=True)
    models.mkdir(exist_ok=True,parents=True)
    suites={'original':validation_cases(),'v02_selection':validation_cases(curriculum()[1]),
            'paraphrases':list(probes()),'lab':[json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines()]}
    selection=validation_cases(generate()[1])
    manifest=dict(device=report(),cases={name:len(rows) for name,rows in suites.items()},models=[])
    for preset in ('nano','micro','lite','standard'):
        run=source/('grove-'+preset)
        path=models/f'Grove-{preset.title()}-v0.3.grove'
        with path.open('xb') as dest, (run/'model.grove').open('rb') as src:
            shutil.copyfileobj(src,dest)
        training=json.loads((run/'training.json').read_text())
        for field in ('train','validation','output'):
            training['config'][field]=Path(training['config'][field]).name
        versions={'v0.3':path}
        if preset!='standard':
            for version in ('v0.1','v0.2'):
                versions[version]=Path('models')/path.name.replace('v0.3',version)
        scores={}
        for version,model in versions.items():
            scores[version]={k:evaluate(model,rows) for k,rows in suites.items()}
            if version=='v0.3':
                scores[version]['selection']=evaluate(model,selection)
            for result in scores[version].values():
                result['model']=model.name
        write(output/(preset+'.json'),dict(training=training,scores=scores))
        item=dict(file=path.name,bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  parameters=training['parameters'],best_epoch=training['best_epoch'],
                  loss=training['history'][training['best_epoch']-1]['validation'],
                  exact={v:{k:r['passed'] for k,r in metrics.items()} for v,metrics in scores.items()})
        manifest['models'].append(item)
        print(item,flush=True)
    write(output/'manifest.json',manifest)
    write(output/'hybrid.json',hybrid(models/'Grove-Lite-v0.3.grove',suites['lab']))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    package(args.source,args.destination)
