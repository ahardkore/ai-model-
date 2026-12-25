"""Corpus-local random indexing. Context vectors use only words in local passages."""
from collections import Counter
import hashlib
import re
import numpy as np

STOP = set('a an the what is are how many can i my do does in of to for where when on and about tell me please'.split())


def terms(text):
    return set(re.findall(r'\w+', text.casefold()))-STOP


def unit(v):
    return v / max(float(np.linalg.norm(v)),1e-8)


def vector(word):
    bits = np.unpackbits(np.frombuffer(hashlib.sha256(word.encode()).digest(),dtype='u1'))
    return (bits.astype('f')*2-1)/16


def build(db):
    db.execute('CREATE TABLE IF NOT EXISTS concepts(term TEXT PRIMARY KEY, vec BLOB)')
    db.execute('CREATE TABLE IF NOT EXISTS passages(id INTEGER PRIMARY KEY, vec BLOB)')
    db.execute('DELETE FROM concepts')
    db.execute('DELETE FROM passages')
    counts = Counter()
    for body, in db.execute('SELECT body FROM docs'):
        counts.update(terms(body))
    contexts = {term:np.zeros(256,'f') for term,_ in counts.most_common(12000)}
    for idx,body in db.execute('SELECT rowid,body FROM docs'):
        words = sorted(terms(body))
        if not words:
            continue
        vec = unit(sum(vector(w)/counts[w]**.5 for w in words))
        for w in words:
            if w in contexts:
                contexts[w] += vec
        db.execute('INSERT INTO passages VALUES(?,?)',(idx,vec.astype('<f4').tobytes()))
    db.executemany('INSERT INTO concepts VALUES(?,?)',((w,unit(v).astype('<f4').tobytes()) for w,v in contexts.items()))


def rank(db, query, limit=3):
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError('Semantic search limit must be 1–30.')
    vectors = []
    for term in sorted(terms(query))[:32]:
        row = db.execute('SELECT vec FROM concepts WHERE term=?',(term,)).fetchone()
        if row:
            vectors.append(np.frombuffer(row[0],'<f4') + vector(term))
    if not vectors:
        return []
    target = unit(sum(vectors))
    import heapq
    candidates = ((float(target @ np.frombuffer(blob,'<f4')),idx) for idx,blob in db.execute('SELECT id,vec FROM passages'))
    return [db.execute('SELECT source,body FROM docs WHERE rowid=?',(idx,)).fetchone()
            for score,idx in heapq.nlargest(limit,candidates) if score>.20]
