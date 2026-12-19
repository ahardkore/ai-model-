"""Small held-out wording probe, not a blind general comprehension benchmark."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import books
from consolidate import consolidate
from lab import evaluate

TEXTS={'archive.txt':'Nila built Arvon in 1927. Tomas built Belin in 1935. Jana built Corin in 1953.',
       'atlas.txt':'Arvon is located in Quito. Belin is located in Bern. Corin is located in Lagos.'}


def run(root):
    db=root/'library.db'
    for name,body in TEXTS.items():
        file=root/name
        file.write_text(body)
        books.learn(db,'demo',file)
    out=consolidate(db,'demo',root,steps=1800)
    training=[json.loads(line) for line in (out/'examples.jsonl').read_text().splitlines()]
    cases=[]
    for actor,obj,year,city in [('Nila','Arvon','1927','Quito'),('Tomas','Belin','1935','Bern'),('Jana','Corin','1953','Lagos')]:
        for q,a in [(f'Who constructed {obj}?',actor),(f'What year was {obj} built?',year),
                    (f'Where is {obj} situated?',city),(f'Where is the site {actor} built?',city)]:
            cases.append(dict(prompt=q,accept=[a],category='new wording'))
    assert not {r['user'] for r in training}.intersection(c['prompt'] for c in cases)
    scores=evaluate(out/'reader.grove',cases)
    scores['model']='v0.5 reading experiment, native INT8'
    scores['training_examples']=len(training)
    scores['npz_training_recall']=json.loads((out/'recall.json').read_text())['passed']
    for row in scores['results']:
        result=books.reply(db,'demo',row['prompt'])
        row['library']=result
        row['library_correct']=result.split(' [')[0].split(' — ')[0] in row['accept']
    scores['library_passed']=sum(r['library_correct'] for r in scores['results'])
    return scores


if __name__=='__main__':
    with TemporaryDirectory() as folder:
        results=run(Path(folder))
        Path('reading_results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
        print('Direct:',results['passed'],'Library:',results['library_passed'],'of',results['total'])
