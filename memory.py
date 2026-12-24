"""Opt-in local GGUF conversation history."""
import database
import json
from contextlib import closing


def history(path, session, *, append=None, clear=False, routing=None):
    with closing(database.connect(path)) as db, db:
        if clear:
            from session_state import advance
            db.execute('BEGIN IMMEDIATE')
            advance(db, session)
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for name in ('chat_routes','turns','facts','work','notes','activity','preferences','readings','readers','books','book_text','chapters','edges','book_words','book_vectors'):
                if name in tables:
                    db.execute(f'DELETE FROM {name} WHERE session=?',(session,))
        if append:
            cursor = db.execute('INSERT INTO turns(session,question,answer) VALUES(?,?,?)', (session, *append))
            if routing is not None:
                db.execute('INSERT INTO chat_routes(turn_id,session,data) VALUES(?,?,?)',
                           (cursor.lastrowid, session, json.dumps(routing, ensure_ascii=False)))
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


def _routing(raw):
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else None
    except (TypeError, ValueError):
        return None


def history_page(path, session, before=None, limit=6):
    """Bounded keyset page, ordered oldest first; cursor never crosses sessions."""
    with closing(database.connect(path)) as db:
        rows = db.execute(
            'SELECT t.id,t.question,t.answer,r.data FROM turns t LEFT JOIN chat_routes r '
            'ON r.turn_id=t.id AND r.session=t.session WHERE t.session=? AND (? IS NULL OR t.id<?) '
            'ORDER BY t.id DESC LIMIT ?', (session, before, before, limit + 1)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    result = dict(turns=[list(row[1:3]) for row in reversed(rows)],
                  before=rows[-1][0] if rows else None, has_more=more)
    routes = [_routing(row[3]) for row in reversed(rows)]
    if any(routes):
        result['turn_routes'] = routes
    return result


def last_routing(path, session):
    with closing(database.connect(path)) as db:
        row = db.execute('SELECT r.data FROM turns t LEFT JOIN chat_routes r ON r.turn_id=t.id AND r.session=t.session '
                         'WHERE t.session=? ORDER BY t.id DESC LIMIT 1', (session,)).fetchone()
    return _routing(row[0]) if row else None
