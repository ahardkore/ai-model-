"""Optional session-local word embeddings trained from adjacent words, NumPy only."""
from collections import Counter
import heapq
import re
import numpy as np
import reader


def words(text):
    return [reader.SYN.get(w,w) for w in re.findall(r'\w+',text.casefold()) if w not in reader.STOP]


def unit(x):
    return x/max(1e-8,float(np.linalg.norm(x)))


def build(db,session):
    db.execute('CREATE TABLE IF NOT EXISTS book_words(session TEXT,term TEXT,vector BLOB,PRIMARY KEY(session,term))')
    db.execute('CREATE TABLE IF NOT EXISTS book_vectors(session TEXT,passage INTEGER,vector BLOB,PRIMARY KEY(session,passage))')
    def rows():
        return db.execute('SELECT rowid,body FROM book_text WHERE session=? ORDER BY rowid',(session,))
    counts=Counter()
    for _,body in rows():
        counts.update(words(body))
        if len(counts)>32000:
            counts=Counter(dict(counts.most_common(16000)))
    vocab={w:i for i,(w,_) in enumerate(counts.most_common(12000))}
    if not vocab:
        raise ValueError('Import books first')
    rng=np.random.default_rng(73)
    # Reservoir sample skip-gram pairs so even the last book can contribute.
    pairs=[]
    total=0
    for _,body in rows():
        ids=[vocab[w] for w in words(body) if w in vocab]
        for i,a in enumerate(ids):
            for b in ids[i+1:i+3]:
                total+=1
                if len(pairs)<50000:
                    pairs.append((a,b))
                else:
                    j=int(rng.integers(total))
                    if j<len(pairs):
                        pairs[j]=(a,b)
    n=len(vocab)
    hidden=rng.normal(0,.1,(n,48)).astype('f')
    output=np.zeros_like(hidden)
    data=np.asarray(pairs,dtype=int).reshape(-1,2)
    for epoch in range(10):
        rng.shuffle(data)
        for i in range(0,len(data),128):
            x,y=data[i:i+128].T[::1 if epoch%2 else -1]
            targets=np.column_stack((y,rng.integers(n,size=(len(x),4))))
            h=hidden[x]
            o=output[targets]
            error=-1/(1+np.exp(-np.clip((h[:,None]*o).sum(2),-20,20)))
            error[:,0]+=1
            change=.06*error[:,:,None]
            np.add.at(hidden,x,(change*o).sum(1))
            np.add.at(output,targets,change*h[:,None])
    clear(db,session)
    vectors={w:unit(hidden[i])/counts[w]**.35 for w,i in vocab.items()}
    db.executemany('INSERT INTO book_words VALUES (?,?,?)',((session,w,v.astype('<f4').tobytes()) for w,v in vectors.items()))
    for idx,body in rows():
        v=sum((vectors[w] for w in set(words(body)) if w in vocab),np.zeros(48,'f'))
        db.execute('INSERT INTO book_vectors VALUES (?,?,?)',(session,idx,unit(v).astype('<f4').tobytes()))
    return f'{n} terms · {len(pairs)} sampled context pairs'


def clear(db,session):
    for table in ('book_vectors','book_words'):
        if db.execute('SELECT 1 FROM sqlite_master WHERE name=?',(table,)).fetchone():
            db.execute(f'DELETE FROM {table} WHERE session=?',(session,))


def find(db,session,query):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='book_words'").fetchone():
        return 'Build embeddings with books.py --embed first.'
    terms=set(words(query))
    q=np.zeros(48,'f')
    for term in terms:
        row=db.execute('SELECT vector FROM book_words WHERE session=? AND term=?',(session,term)).fetchone()
        if row:
            q+=np.frombuffer(row[0],'<f4')
    if not q.any():
        return 'No indexed terms. Rebuild embeddings after changing the library.'
    q=unit(q)
    rows=db.execute('SELECT passage,vector FROM book_vectors WHERE session=?',(session,))
    top=heapq.nlargest(3,((float(q@np.frombuffer(blob,'<f4')),idx) for idx,blob in rows))
    hits=[]
    for score,idx in top:
        name,seq,body=db.execute('SELECT b.name,t.seq,t.body FROM book_text t JOIN books b ON t.book=b.id WHERE t.rowid=? AND t.session=?',(idx,session)).fetchone()
        hits.append(f'[{name} #{seq} · similarity {score:.2f}] {body.strip()}')
    return '\n'.join(hits)
