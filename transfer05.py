"""Diagnostic with a mix of first, middle and last answer positions."""
import json
from pathlib import Path
from span_reader import WEIGHTS,select
from lab import evaluate

if __name__=='__main__':
    rows=[json.loads(line) for line in Path('reading_transfer.jsonl').read_text().splitlines()]
    weights=json.loads(WEIGHTS.read_text())
    cases=[]
    for r in rows:
        r['Span']=select(r['body'],r['question'],weights)[0]
        cases.append(dict(prompt=r['body']+' '+r['question'],category='transfer',accept=[r['answer']]))
    for model in ('Pocket','Reader'):
        report=evaluate(Path('models')/f'Grove-{model}-v0.5.grove',cases,length=12)
        for row,item in zip(rows,report['results']):
            row[model]=item['response']
    scores={m:sum(r[m]==r['answer'] for r in rows) for m in ('Span','Pocket','Reader')}
    print(scores)
    Path('releases/v0.5/transfer.json').write_text(json.dumps(dict(scores=scores,total=len(rows),results=rows),indent=2)+'\n')
