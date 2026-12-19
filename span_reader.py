"""Small learned word selector for explicit passage questions. Never generates tokens."""
import json
from pathlib import Path
import re

import numpy as np
from passage05 import splits

WEIGHTS=Path(__file__).with_name('models')/'Grove-Span-v0.5.json'
TOKEN=r"[\w]+(?:[-'.][\w]+)*"


def encode(body,question):
    query=set(re.findall(TOKEN,question.casefold()))
    rows=[]
    candidates=[]
    for sentence in re.split(r'(?<=[.!?])\s+|\n+',body.strip()):
        words=re.findall(TOKEN,sentence)
        present=[w.casefold() in query for w in words]
        matches=sum(present)
        for i,w in enumerate(words):
            rows.append([1.,float(present[i]),float(present[0]),float(i==0),float(i==len(words)-1),
                         i/max(len(words)-1,1),matches/len(words),float(w.isdigit()),
                         float(i>0 and present[i-1]),float(i+1<len(words) and present[i+1])])
            candidates.append((w,sentence))
    return candidates,np.asarray(rows)


def fit(records):
    rng=np.random.default_rng(81)
    first=rng.normal(0,.2,(10,16))
    last=rng.normal(0,.2,16)
    samples=[]
    for row in records:
        text=row['evidence']
        choices,x=encode(text,row['user'][len(text):])
        targets=[i for i,(word,_) in enumerate(choices) if word==row['assistant']]
        if len(targets)==1:
            samples.append((x,targets[0]))
    if not samples:
        raise ValueError('Need unique single-word targets')
    for _ in range(5):
        rng.shuffle(samples)
        for x,target in samples:
            h=np.tanh(x@first)
            logits=h@last
            p=np.exp(logits-logits.max())
            p/=p.sum()
            p[target]-=1
            first-=.03*x.T@((1-h*h)*np.outer(p,last))
            last-=.03*h.T@p
    return dict(first=first.tolist(),last=last.tolist())


def select(body,question,weights):
    choices,x=encode(body,question)
    if not choices:
        raise ValueError('No words found in the passage')
    scores=np.tanh(x@np.asarray(weights['first']))@np.asarray(weights['last'])
    return choices[int(scores.argmax())]


def respond(text):
    body,sep,q=text.partition('|')
    if not sep or not q.strip() or not body.strip():
        return 'Use /span passage | question (single-word answers)'
    word,evidence=select(body,q,json.loads(WEIGHTS.read_text()))
    return f'{word} — “{evidence.strip()}”'


if __name__=='__main__':
    train,_,test=splits()
    weights=fit(train)
    WEIGHTS.write_text(json.dumps(weights,indent=2)+'\n')
    results=[]
    for row in test:
        passage=row['evidence']
        pred,_=select(passage,row['user'][len(passage):],weights)
        results.append(dict(**row,answer=pred,passed=pred==row['assistant']))
    report=dict(total=len(results),passed=sum(r['passed'] for r in results),results=results)
    Path('releases/v0.5/span.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['passed'],report['total'])
