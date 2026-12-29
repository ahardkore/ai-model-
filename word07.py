"""Experimental arithmetic program selection, separate from verified symbolic tools."""
from functools import lru_cache
from fractions import Fraction
from pathlib import Path
import hashlib
import json
import re
import numpy as np

MODEL=Path(__file__).with_name('models')/'Grove-Word-v0.7.npz'
WIDTH=4096
SMALL=dict(zip('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(),range(21), strict=False))
SMALL.update(half='1/2',twice=2,double=2,dozen=12)


def parse(text):
    text=re.sub(r'(?<=\d),(?=\d{3}\b)','',text.lower())
    tokens=re.findall(r'\d+(?:\.\d+)?|[a-z]+|[%$?]',text)
    numbers=[]
    features=['bias']
    for i,w in enumerate(tokens):
        if w in SMALL or w[0].isdigit():
            number=Fraction(SMALL.get(w,w))
            if tokens[i+1:i+2] in (['%'],['percent']):
                number/=100
            numbers.append(number)
            if len(numbers)>3:
                return None
            tokens[i]='#'+str(len(numbers))
            features.append(tokens[i]+('fraction' if number.denominator!=1 else 'int'))
    if len(numbers)<2:
        return None
    for i,a in enumerate(numbers):
        for j,b in enumerate(numbers[:i]):
            features.append(f'{i}gt{j}={a>b}')
            features.append(f'{i}div{j}={bool(b and a%b==0)}')
    for i,t in enumerate(tokens):
        features.append(t)
        if i:
            features.append(tokens[i-1]+' '+t)
        if t.startswith('#'):
            for near in tokens[max(0,i-3):i+4]:
                features.append(t+':'+near)
    ids=sorted({int.from_bytes(hashlib.blake2b(f.encode(),digest_size=4).digest(),'little')%WIDTH for f in features})
    return numbers,ids


def combine(a,b):
    x,s=a
    y,t=b
    return [(x+y,f'({s}+{t})'),(x*y,f'({s}*{t})'),(x-y,f'({s}-{t})'),(y-x,f'({t}-{s})'),
            (x/y if y else None,f'({s}/{t})'),(y/x if x else None,f'({t}/{s})')]


def programs(numbers):
    items=[(x,str(x) if x.denominator==1 else f'({x})') for x in numbers]
    if len(items)==2:
        return combine(*items)
    result=[]
    for i,item in enumerate(items):
        for intermediate in combine(*(items[:i]+items[i+1:])):
            result.extend(combine(intermediate,item) if intermediate[0] is not None else [(None,'')]*6)
    return result


@lru_cache(maxsize=1)
def load():
    with np.load(MODEL,allow_pickle=False) as data:
        return {int(k):data[k].astype('f') for k in data.files}


def predict(text,model=None):
    parsed=parse(text)
    if not parsed:
        return None
    numbers,ids=parsed
    weights=load() if model is None else model
    scores=weights[len(numbers)][:,ids].sum(1)
    candidates=programs(numbers)
    # Equivalent expressions (including commutative operations) vote together.
    votes={}
    for i in np.argsort(-scores):
        value,expression=candidates[i]
        if value is not None:
            vote=votes.setdefault(value,[0.,expression])
            vote[0]+=float(np.exp(scores[i]-scores.max()))
    winner=max(votes,key=lambda k:votes[k][0])
    return winner,votes[winner][1]


def respond(text):
    result=predict(text)
    if result is None:
        return 'Use /word with two or three quantities. This experimental parser cannot represent this question.'
    answer,expression=result
    return f'Estimated answer: {answer} · Inferred calculation: {expression}. Check the interpretation.'


def records(file):
    for line in file.read_text().splitlines():
        r=json.loads(line)
        yield r['question'],Fraction(r['answer'].split('#### ')[-1].strip().replace(',',''))


def fit(file):
    rng=np.random.default_rng(97)
    data=[]
    weights={2:np.zeros((6,WIDTH),'f'),3:np.zeros((108,WIDTH),'f')}
    for text,answer in records(file):
        parsed=parse(text)
        if not parsed:
            continue
        numbers,ids=parsed
        target=np.array([v==answer for v,_ in programs(numbers)],dtype='f')
        if target.any():
            data.append((len(numbers),ids,target/target.sum()))
    for epoch in range(12):
        rng.shuffle(data)
        for n,ids,target in data:
            w=weights[n]
            logits=w[:,ids].sum(1)
            prob=np.exp(logits-logits.max())
            w[:,ids]+=(.045/(1+epoch*.2))*(target-prob/prob.sum())[:,None]
    np.savez_compressed(MODEL,**{str(k):v.astype('f2') for k,v in weights.items()})
    return len(data)


if __name__=='__main__':
    import sys
    train,test=map(Path,sys.argv[1:])
    used=fit(train)
    questions={q for q,_ in records(train)}
    cases=list(records(test))[:1000]
    attempted=0
    correct=[]
    overlap=[]
    for i,(q,a) in enumerate(cases):
        if q in questions:
            overlap.append(i)
        pred=predict(q)
        if pred:
            attempted+=1
            if pred[0]==a:
                correct.append(i)
    result=dict(train_total=len(questions),training_matches=used,total=len(cases),attempted=attempted,
                correct=len(correct),exact_question_overlap=overlap,correct_indices=correct,
                sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (train,test,MODEL)})
    print(result)
    Path('releases/v0.7/programs.json').write_text(json.dumps(result,indent=2)+'\n')
