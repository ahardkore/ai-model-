"""Opt-in local GGUF conversation history."""
from contextlib import closing
import sqlite3


def history(path, session, *, append=None, clear=False):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS turns (id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT)')
        if clear:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in ('turns','facts','work','notes','activity','preferences','readings','readers','books','book_text','chapters','edges','book_words','book_vectors'):
                if name in tables:
                    db.execute(f'DELETE FROM {name} WHERE session=?',(session,))
        if append:
            db.execute('INSERT INTO turns(session,question,answer) VALUES(?,?,?)', (session, *append))
        return db.execute('SELECT question,answer FROM turns WHERE session=? ORDER BY id DESC LIMIT 6', (session,)).fetchall()


def messages(question, policy, recent, tokenize):
    prefix = [{'role':'system', 'content':policy}] if policy else []
    tail = [{'role':'user', 'content':question}]
    # Leave space for chat template delimiters and 128 output tokens.
    budget = 800 - sum(len(tokenize(m['content'].encode())) for m in prefix + tail)
    for q, a in recent:
        budget -= len(tokenize(q.encode())) + len(tokenize(a.encode())) + 32
        if budget < 0:
            break
        tail[:0] = [{'role':'user','content':q}, {'role':'assistant','content':a}]
    return prefix + tail
