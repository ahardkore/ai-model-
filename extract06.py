"""Local extractive QA: contextual word features, learned start and end distributions."""
from functools import lru_cache
from pathlib import Path
import re
import numpy as np

MODEL=Path(__file__).with_name('models')/'Grove-Extract-v0.6.npz'
WORDS=re.compile(r"\w+(?:[’']\w+)*|[^\w\s]")
STOP=set('in to the an a and or of on as at by is did does was were are what who which how when where why for from with has had do have be it many much'.split())
PREP=set('in at on after before during between until to from since near around'.split())
LINK=set('is are was were called became named known means'.split())


def stem(w):
    return re.sub(r'(?<=\w{3})(?:ing|ed|es|s)$','',w)


def encode(text,question):
    spans=[m.span() for m in WORDS.finditer(text)]
    if not spans:
        raise ValueError('No passage words')
    q=question.casefold()
    ask=re.findall(r'\w+',q)
    terms=set(ask)-STOP
    stems={stem(t) for t in terms}
    kind=[q.startswith(k) for k in ('who','when','where','how many','how much','why','which','what')]
    kind+=[bool(set(ask)&set(group.split())) for group in ('year date time','number amount percent percentage','name person','country city state')]
    raw=[text[a:b] for a,b in spans]
    words=[s.casefold() for s in raw]
    n=len(words)
    match=np.array([w in terms or stem(w) in stems for w in words],dtype='f')
    shared=np.zeros((n,5),dtype='f')
    first=0
    for i,w in enumerate(words):
        if w in ('.','!','?') or i==n-1:
            last=i+1
            overlap=len(set(words[first:last])&terms)
            shared[first:last,0]=overlap/max(1,len(terms))
            shared[first:last,1]=min(1,overlap/4)
            shared[first:last,2]=min(1,first/max(n,1))
            shared[first,3]=1
            shared[max(first,i-1 if w in '.!?' else i),4]=1
            first=last
    base=np.array([[match[i],w in ask,w in STOP,s[0].isupper(),s.isupper(),s.isnumeric(),
                    bool(re.search(r'\d',s)),len(s)==4 and s.isdigit(),min(len(s),12)/12,
                    not s[0].isalnum(),w in PREP,w in LINK,w in ('a','an','the'),w=='of',w=='by',
                    w in (',',';',':'),w in ('.','!','?'),w.endswith(('ed','ing')),w in ('and','or'),
                    w in ('"','“','”','(',')'),w in ('because','due','since')] for i,(w,s) in enumerate(zip(words,raw, strict=False))],dtype='f')
    pad=np.pad(base,((2,2),(0,0)))
    # Neighboring roles and question-term density on each side of every word.
    prefix=np.r_[0.,np.cumsum(match)]
    pos=np.arange(n)
    context=[]
    for width in (3,10,24):
        context.extend([(prefix[pos]-prefix[np.maximum(pos-width,0)])/3,
                        (prefix[np.minimum(pos+width+1,n)]-prefix[pos+1])/3])
    return spans,np.column_stack([*(pad[i:i+n] for i in range(5)),shared,*context,np.tile(kind,(n,1)),np.ones(n)]).astype('f')


def decode(scores,limit=16):
    # Search only contiguous spans. Never combine boundaries from different sources.
    best=(-np.inf,0,0)
    for d in range(min(len(scores),limit)):
        values=scores[:len(scores)-d,0]+scores[d:,1]-.08*d
        i=int(values.argmax())
        if values[i]>best[0]:
            best=(values[i],i,i+d)
    return best[1:]


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL,allow_pickle=False) as f:
        return f['hidden'].astype('f'),f['heads'].astype('f')


def select(body,question,model=None):
    if not question.strip():
        raise ValueError('Enter a question')
    hidden,heads=weights() if model is None else model
    spans,x=encode(body,question)
    scores=np.tanh(x@hidden)@heads
    i,j=decode(scores)
    start,end=spans[i][0],spans[j][1]
    left=max(0,start-100)
    right=min(len(body),end+100)
    return body[start:end],body[left:right].strip()


def respond(text):
    body,sep,q=text.rpartition('|')
    if not sep or not body.strip() or not q.strip():
        return 'Use /extract passage | question'
    if len(text)>32768:
        return "For long documents, import the book and use /findanswer question."
    answer,quote=select(body.strip(),q.strip())
    return f'{answer} — “{quote}”'
