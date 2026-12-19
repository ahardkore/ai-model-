"""Evaluate release weights on older probes and full-library retrieval separately."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import statistics
import books
from extract06 import select
from train06 import metrics,load
from passage05 import splits


def evaluate(dev):
    start=perf_counter()
    probes=[(r['evidence'],r['user'][len(r['evidence']):].strip(),r['assistant']) for r in splits()[2]]
    transfer=[json.loads(line) for line in Path('reading_transfer.jsonl').read_text().splitlines()]
    prior={}
    for name,group in [('structured',probes),('transfer',[(r['body'],r['question'],r['answer']) for r in transfer])]:
        prior[name]=dict(total=len(group),exact=sum(select(t,q)[0]==a for t,q,a in group))
    result=Path('releases/v0.6')
    ids={r['id'] for r in json.loads((result/'initial.json').read_text())}
    questions=[r for r in load(dev) if r[1] in ids]
    assert len(questions)==1000
    with TemporaryDirectory() as tmp:
        db=Path(tmp)/'library.db'
        text=Path(tmp)/'dev.txt'
        contexts=list(dict.fromkeys(r[2] for r in questions))
        text.write_text('\n\n'.join(contexts),encoding='utf8')
        books.learn(db,'lab',text)
        hits=correct=0
        times=[]
        for _,key,body,q,answers in questions:
            t=perf_counter()
            rows=books.candidates(db,'lab',q)
            if rows:
                passage=rows[0][-1]
                hits+=int(any(a['text'] in passage for a in answers))
                pred,_=select(passage,q)
                correct+=max(metrics(pred,r['text'])[0] for r in answers)
            times.append(1000*(perf_counter()-t))
    return dict(prior=prior,paragraphs=len(contexts),total=len(questions),answer_present_in_first=hits,
                library_exact=correct,library_median_ms=statistics.median(times),elapsed_seconds=perf_counter()-start)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('dev',type=Path)
    args=p.parse_args()
    print(json.dumps(evaluate(args.dev),indent=2))
