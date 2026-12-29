"""Train a small local extractive model on a user-supplied SQuAD 1.1 split."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re
import string
from time import perf_counter
import numpy as np
from extract06 import encode,select,MODEL
import span_reader


def load(path):
    for article in json.loads(path.read_text())['data']:
        for p in article['paragraphs']:
            for row in p['qas']:
                if row['answers']:
                    yield (article['title'],row['id'],p['context'],row['question'],row['answers'])


def prepare(rows):
    features=[]
    for _,_,text,q,refs in rows:
        spans,x=encode(text,q)
        start=refs[0]['answer_start']
        end=start+len(refs[0]['text'])
        indices=[i for i,(a,b) in enumerate(spans) if a<end and b>start]
        if indices:
            features.append((x,indices[0],indices[-1]))
    return features


def optimize(data,model,epochs,rate,seed):
    rng=np.random.default_rng(seed)
    if model is None:
        model=[rng.normal(0,.13,(data[0][0].shape[1],48)).astype('f'),rng.normal(0,.12,(48,2)).astype('f')]
    m,v=[[np.zeros_like(w) for w in model] for _ in range(2)]
    step=0
    for epoch in range(epochs):
        order=rng.permutation(len(data))
        for i in range(0,len(data),24):
            batch=[data[k] for k in order[i:i+24]]
            X=np.concatenate([sample[0] for sample in batch])
            h=np.tanh(X@model[0])
            logits=h@model[1]
            offset=0
            for x,a,b in batch:
                p=logits[offset:offset+len(x)]
                p-=p.max(0)
                np.exp(p,out=p)
                p/=p.sum(0)
                p[a,0]-=1
                p[b,1]-=1
                offset+=len(x)
            logits/=len(batch)
            grads=[X.T@((logits@model[1].T)*(1-h*h)),h.T@logits]
            step+=1
            for w,g,mean,var in zip(model,grads,m,v, strict=False):
                mean*=.9
                mean+=.1*g
                var*=.999
                var+=.001*g*g
                w-=rate*(mean/(1-.9**step))/(np.sqrt(var/(1-.999**step))+1e-8)
        print('epoch',epoch+1,flush=True)
    return model


def normalize(s):
    s=s.lower().translate(str.maketrans('','',string.punctuation))
    return ' '.join(re.sub(r'\b(a|an|the)\b',' ',s).split())


def metrics(pred,truth):
    a,b=normalize(pred).split(),normalize(truth).split()
    intersection=sum((Counter(a)&Counter(b)).values())
    return int(a==b),2*intersection/(len(a)+len(b)) if a or b else 1.


def evaluate(rows,model=None,old=False):
    prior=json.loads(span_reader.WEIGHTS.read_text()) if old else None
    details=[]
    for _,key,text,q,refs in rows:
        start=perf_counter()
        answer=(span_reader.select(text,q,prior) if old else select(text,q,model))[0]
        ms=(perf_counter()-start)*1000
        em,f1=map(max,zip(*(metrics(answer,r['text']) for r in refs), strict=False))
        details.append(dict(id=key,em=em,f1=round(f1,5),ms=ms))
    return dict(total=len(rows),exact=sum(r['em'] for r in details),mean_f1=np.mean([r['f1'] for r in details]),
                median_ms=np.median([r['ms'] for r in details]),cases=details)


def release(train,dev):
    rng=random.Random(86)
    rows=list(load(train))
    rng.shuffle(rows)
    reserve={r[0] for r in rows[:24]}
    holdout=set(sorted(reserve)[:6])
    practice=[r for r in rows if r[0] in reserve-holdout][:600]
    training=[r for r in rows if r[0] not in reserve][:10000]
    del rows
    test=rng.sample(list(load(dev)),1000)
    assert not {r[2] for r in training+practice}.intersection(r[2] for r in test)
    samples=prepare(training)
    initial=optimize(samples,None,6,.006,89)
    trial=evaluate(practice,initial)
    faults=[row for row,score in zip(practice,trial['cases'], strict=False) if not score['em']]
    updated=optimize(samples+prepare(faults)*3,[w.copy() for w in initial],2,.001,90)
    review=evaluate(practice,updated)
    # A separate untouched article sample decides whether to keep the update.
    validation=[r for r in load(train) if r[0] in holdout][:300]
    assert validation
    before,after=[evaluate(validation,m)['mean_f1'] for m in [initial,updated]]
    chosen=updated if after>before else initial
    np.savez_compressed(MODEL,hidden=chosen[0],heads=chosen[1])
    out=Path('releases/v0.6');out.mkdir(parents=True,exist_ok=True)
    scores=dict(train=len(samples),practice=len(practice),mistakes=len(faults),review_correct=review['exact'],
                validation=len(validation),validation_f1=[before,after],selected='review' if chosen is updated else 'initial',
                sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (train,dev,MODEL)})
    for name,model in [('v05',None),('initial',initial),('review',updated)]:
        result=evaluate(test,model,old=name=='v05')
        (out/(name+'.json')).write_text(json.dumps(result.pop('cases'))+'\n')
        scores[name]=result
    print(scores)
    (out/'scores.json').write_text(json.dumps(scores,indent=2)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('train',type=Path)
    p.add_argument('dev',type=Path)
    args=p.parse_args()
    release(args.train,args.dev)
