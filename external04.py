"""Out-of-template check on a local copy of the GSM8K test split."""
from pathlib import Path
import hashlib,json,sys
from lab import evaluate
from lab_hybrid import run

if __name__=='__main__':
    data=Path(sys.argv[1]).read_bytes()
    rows=[json.loads(line) for line in data.splitlines()[:1000]]
    cases=[dict(category='word_problem',prompt=r['question'],accept=[r['answer'].split('#### ')[-1].replace(',','').strip()]) for r in rows]
    model=Path('models/Grove-Lite-v0.4.grove')
    result=dict(source='https://github.com/openai/grade-school-math/blob/master/grade_school_math/data/test.jsonl',
                sha256=hashlib.sha256(data).hexdigest(),model=model.name,total=len(cases))
    for key,fn in [('neural',evaluate),('assistant',run)]:
        scores=fn(model,cases)
        result[key+'_correct_indices']=[i for i,row in enumerate(scores['results']) if row['passed']]
    print(json.dumps(result,indent=2))
