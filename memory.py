"""Opt-in local GGUF conversation history."""
import database
from contextlib import closing


def history(path, session, *, append=None, clear=False):
    with closing(database.connect(path)) as db, db:
        if clear:
            from session_state import advance
            db.execute('BEGIN IMMEDIATE')
            advance(db, session)
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in ('turns','facts','work','notes','activity','preferences','readings','readers','books','book_text','chapters','edges','book_words','book_vectors'):
                if name in tables:
                    db.execute(f'DELETE FROM {name} WHERE session=?',(session,))
        if append:
            db.execute('INSERT INTO turns(session,question,answer) VALUES(?,?,?)', (session, *append))
        return db.execute('SELECT question,answer FROM turns WHERE session=? ORDER BY id DESC LIMIT 6', (session,)).fetchall()


def messages(question, policy, recent, tokenize, budget=800):
    prefix = [{'role':'system', 'content':policy}] if policy else []
    tail = [{'role':'user', 'content':question}]
    # Leave space for chat template delimiters and 128 output tokens.
    budget = budget - sum(len(tokenize(m['content'].encode())) for m in prefix + tail)
    if budget < 0:
        raise ValueError('Question and system instructions exceed the conversation context budget; shorten them.')
    for q, a in recent:
        budget -= len(tokenize(q.encode())) + len(tokenize(a.encode())) + 32
        if budget < 0:
            break
        tail[:0] = [{'role':'user','content':q}, {'role':'assistant','content':a}]
    return prefix + tail


def history_page(path, session, before=None, limit=6):
    """Bounded keyset page, ordered oldest first; cursor never crosses sessions."""
    with closing(database.connect(path)) as db:
        rows = db.execute(
            'SELECT id,question,answer FROM turns WHERE session=? AND (? IS NULL OR id<?) '
            'ORDER BY id DESC LIMIT ?', (session, before, before, limit + 1)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    return dict(turns=[list(row[1:]) for row in reversed(rows)],
                before=rows[-1][0] if rows else None, has_more=more)
