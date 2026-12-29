"""Session-local extractive reader and online relevance model. Only source text is studied."""
from contextlib import closing
import hashlib
import json
import math
import re
import database

STOP=set('a an the is are was were did does do of for to in on at by what which who where when why how much many long tell me about according passage'.split())
SYN={'located':'location','based':'location','built':'build','constructed':'build','created':'build',
     'designed':'design','invented':'invent','ran':'run','operated':'run','lasted':'run','uses':'use',
     'contains':'contain','holds':'contain','stores':'store','produces':'produce','requires':'require',
     'needs':'require','measures':'measure','caused':'cause','because':'cause','founded':'found','electricity':'power','automobile':'car','vehicle':'car','situated':'location',
     'authored':'write','wrote':'write','stopped':'stop','failed':'fail'}


def tokens(text):
    return {SYN.get(w,w) for w in re.findall(r'\w+',text.casefold()) if w not in STOP}


def extract(sentence):
    """Yield alternate questions with answer spans verbatim from one sentence."""
    s=sentence.rstrip('.!?')
    if m:=re.fullmatch(r'(.+?) because (.+)',s,re.I):
        clause=m[1]
        subject,_,verb=clause.rpartition(' ')
        if verb.lower() in ('stopped','failed','started','ended'):
            root={'stopped':'stop','failed':'fail','started':'start','ended':'end'}[verb.lower()]
            yield [f'Why did {subject} {root}?',f'What caused {subject} to {root}?'],m[2]
        else:
            yield [f'Why: {clause}?'],m[2]
        s=m[1]
    if m:=re.fullmatch(r'(.+?) (?:is|was|are|were) (?:(?:located|based|stored|kept) )?(?:in|at|inside|near) (.+)',s,re.I):
        yield [f'Where is {m[1]}?',f'What is the location of {m[1]}?'],m[2]
    elif m:=re.fullmatch(r'(.+?) (is|was|are|were) (.+)',s,re.I):
        yield [f'What {m[2]} {m[1]}?',f'Tell me about {m[1]}.'],m[3]
    if m:=re.fullmatch(r'(.+?) (built|designed|founded|invented|created|constructed) (.+?)(?: in (\d{4}))?',s,re.I):
        actor,verb,obj,year=m.groups()
        yield [f'Who {verb} {obj}?',f'Who was {obj} {verb} by?'],actor
        yield [f'What did {actor} {SYN[verb.lower()]}?'],obj
        if year:
            yield [f'When was {obj} {verb}?',f'When did {actor} {SYN[verb.lower()]} {obj}?'],year
    if m:=re.fullmatch(r'(.+?) (uses|contains|holds|stores|produces|requires|needs|measures) (.+)',s,re.I):
        yield [f'What does {m[1]} {m[2][:-1]}?',f'What does {m[1]} {SYN[m[2].lower()]}?'],m[3]
    if m:=re.fullmatch(r'(.+?) (ran|operated|lasted|worked) for (.+)',s,re.I):
        verb='run' if m[2].lower()=='ran' else m[2][:-2] if m[2].lower()!='operated' else 'operate'
        yield [f'How long did {m[1]} {verb}?',f'What was the duration of {m[1]}?'],m[3]
    if m:=re.fullmatch(r'(.+?) (opened|started|ended|arrived|departed) (?:on|in|at) (.+)',s,re.I):
        verb='arrive' if m[2].lower()=='arrived' else m[2][:-2]
        yield [f'When did {m[1]} {verb}?'],m[3]


def kind(q):
    return q.casefold().split()[0] if q.strip() else ''


def features(q,card):
    qs,answer,sentence=card
    query=tokens(q)
    words=tokens(sentence)
    options=[tokens(t) for t in qs]
    coverage=max(len(query & t)/max(1,len(query | t)) for t in options)
    return [1.,coverage,len(query & words)/max(1,len(query)),float(any(kind(t)==kind(q) for t in qs)),
            float(any(q.casefold().rstrip('?.')==t.casefold().rstrip('?.') for t in qs))]


def dot(w,x):
    return sum(a*b for a,b in zip(w,x, strict=False))


def fit(cards):
    # Pairwise logistic regression on generated paraphrases vs nearby distractors.
    weights=[0.,2.,1.,1.,1.]
    pairs=[]
    for i,card in enumerate(cards):
        for q in card[0]:
            positive=features(q,card)
            # A shuffled unrelated question is a negative even in a one-fact session.
            pairs.append([a-b for a,b in zip(positive,features('',card), strict=False)])
            for other in cards[max(0,i-2):i]+cards[i+1:i+3]:
                if other[1]!=card[1]:
                    pairs.append([a-b for a,b in zip(positive,features(q,other), strict=False)])
    for _ in range(4):
        for row in pairs:
            step=.08/(1+math.exp(min(50,dot(weights,row))))
            weights=[w+step*x for w,x in zip(weights,row, strict=False)]
    return weights


def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS readings(session TEXT, digest TEXT, source TEXT, body TEXT, cards TEXT, PRIMARY KEY(session,digest))')
    db.execute('CREATE TABLE IF NOT EXISTS readers(session TEXT PRIMARY KEY, weights TEXT)')


def load(db,session):
    entries=db.execute('SELECT source,body,cards FROM readings WHERE session=? ORDER BY rowid',(session,)).fetchall()
    return [(name,body,json.loads(cards)) for name,body,cards in entries]


def sentences(body):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+',body) if s.strip()]


def study(path,session,body,source=None):
    body=body.strip()
    if not body:
        raise ValueError('Use /study followed by a passage.')
    digest=hashlib.sha256(body.encode()).hexdigest()
    source=source or digest[:10]
    cards=[]
    for s in sentences(body):
        for qs,answer in extract(s):
            cards.append([list(dict.fromkeys(qs)),answer,s])
    with closing(database.connect(path)) as db,db:
        init(db)
        added=db.execute('INSERT OR IGNORE INTO readings VALUES (?,?,?,?,?)',
                         (session,digest,source,body,json.dumps(cards))).rowcount
        if not added:
            return 'Already studied this passage.'
        all_cards=[c for _,_,group in load(db,session) for c in group]
        db.execute('INSERT OR REPLACE INTO readers VALUES (?,?)',(session,json.dumps(fit(all_cards))))
    return f'Studied [{source}]: {len(sentences(body))} sentences, {sum(len(c[0]) for c in cards)} training examples. Ask with /ask or use /readings.'


def examples(path,session):
    with closing(database.connect(path)) as db,db:
        init(db)
        for source,_,cards in load(db,session):
            for qs,answer,sentence in cards:
                for q in qs:
                    yield dict(user=q,assistant=answer,source=source,evidence=sentence)


def answer(path,session,q,explicit=False):
    with closing(database.connect(path)) as db,db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='readers'").fetchone():
            return None
        row=db.execute('SELECT weights FROM readers WHERE session=?',(session,)).fetchone()
        if not row:
            return None
        weights=json.loads(row[0]); entries=load(db,session)
    if not q.strip():
        return None
    q=re.sub(r'^what year (?:was|did) ',lambda m:'When '+m[0].split()[-1]+' ',q.strip(),flags=re.I)
    q=re.sub(r'^in (?:which|what) (?:city|town|country) ', 'Where ',q,flags=re.I)
    # Join an author relation with a location relation, citing both statements.
    join=re.fullmatch(r'where (?:is|was) (?:the )?(?:thing|device|project|site|station) (?:that )?(.+?) (built|designed|created|founded)\??',q,re.I)
    if join:
        hits=[]
        for name,_,cards in entries:
            for qs,obj,s in cards:
                if f'what did {join[1]} {SYN[join[2].lower()]}?'.casefold() not in [t.casefold() for t in qs]:
                    continue
                for other,_,facts in entries:
                    for questions,place,sentence in facts:
                        if f'where is {obj}?'.casefold() in [t.casefold() for t in questions]:
                            hits.append(f'{place} [{name}] “{s}” [{other}] “{sentence}”')
        return '\n'.join(hits[:4]) or None
    ranked=[]
    for name,body,cards in entries:
        for card in cards:
            qs,value,s=card
            x=features(q,card)
            # A shared name alone does not establish the requested relation.
            paraphrase=explicit and x[3] and x[1]>=.5 and len(tokens(q)&tokens(s))>=2
            if x[4] or (x[1]==1 and x[3]) or paraphrase:
                ranked.append((dot(weights,x),value,name,s))
    if ranked:
        best=max(ranked)[0]
        ties=list(dict.fromkeys((v,n,s) for score,v,n,s in ranked if score==best))
        return '\n'.join(f'{v} [{n}] “{s}”' for v,n,s in ties[:4])
    if explicit:
        matches=[(len(tokens(q)&tokens(s)),name,s) for name,body,_ in entries for s in sentences(body)]
        if matches and max(matches)[0]:
            return 'Related evidence:\n'+'\n'.join(f'[{name}] {s}' for score,name,s in sorted(matches,reverse=True)[:3] if score)


def command(path,session,text):
    cmd,_,payload=text.partition(' ')
    if cmd=='/study':
        return study(path,session,payload)
    if cmd=='/ask':
        return answer(path,session,payload,True) or 'No matching evidence in this session.'
    if cmd=='/readings':
        with closing(database.connect(path)) as db,db:
            init(db)
            return '\n'.join(f'[{name}] {len(cards)} facts · {body[:100]}' for name,body,cards in load(db,session)) or 'No readings yet.'
    if cmd=='/unlearn':
        with closing(database.connect(path)) as db,db:
            init(db)
            for table in ('readings','readers'):
                db.execute(f'DELETE FROM {table} WHERE session=?',(session,))
        return 'Reading model and passages removed. Chat history and exported models are unchanged.'
