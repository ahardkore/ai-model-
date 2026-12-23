"""Session-local project records, searchable history and portable snapshots."""
import database
from contextlib import contextmanager, closing
from datetime import datetime
from reminder_time import normalize as reminder_time
import heapq
import re

FIELDS = {
    'turns': 'question,answer', 'facts': 'question,answer', 'notes': 'title,body',
    'work': 'body,due,done', 'activity': 'stamp,command', 'preferences': 'title,body',
}


@contextmanager
def connect(path):
    with closing(database.connect(path)) as db, db:
        db.execute('BEGIN')
        yield db


def search(db, session, query, limit=20, skip=0):
    terms = set(re.findall(r'\w+',query.casefold()))
    if not terms:
        return db.execute('SELECT id,question,answer FROM turns WHERE session=? ORDER BY id DESC LIMIT ? OFFSET ?', (session,limit,skip)).fetchall()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='turns_fts'").fetchone():
        # Query tokens, never raw MATCH syntax; weight question matches higher.
        match = ' OR '.join('"' + term + '"' for term in sorted(terms)[:32])
        return db.execute("""SELECT t.id,t.question,t.answer FROM turns_fts
            JOIN turns t ON t.id=turns_fts.rowid
            WHERE turns_fts MATCH ? AND t.session=?
              AND t.question NOT LIKE '/history%' AND t.question NOT LIKE '/summary%'
              AND t.id NOT IN (SELECT id FROM turns WHERE session=? ORDER BY id DESC LIMIT ?)
            ORDER BY bm25(turns_fts,2.0,1.0),t.id DESC LIMIT ?""",
            (match,session,session,skip,limit)).fetchall()
    # Builds without FTS5 search at most the latest 1000 turns, never all history.
    rows = db.execute('SELECT id,question,answer FROM turns WHERE session=? ORDER BY id DESC LIMIT 1000 OFFSET ?', (session,skip))
    def ranked():
        for idx,q,a in rows:
            if q.startswith(('/history','/summary')):
                continue
            question, answer = q.casefold(), a.casefold()
            score = sum(2 for term in terms if term in question) + sum(1 for term in terms if term in answer)
            if score:
                yield score,idx,q,a
    return [(i,q,a) for _,i,q,a in heapq.nlargest(limit, ranked())]


def context(path, session, text):
    with connect(path) as db:
        prefs = db.execute('SELECT title,body FROM preferences WHERE session=? ORDER BY rowid DESC LIMIT 8',(session,))
        profile = '\n'.join(f'{k}: {v}' for k,v in prefs)[:500]
        query = ' '.join(w for w in re.findall(r'\w+',text.lower()) if len(w)>3 and w not in ('what','when','where','this','that','about','which','have','would','could','please'))
        older = search(db,session,query,2,6) if query else []
        return profile, [(q[:160],a[:300]) for _,q,a in older]


def summary(db,session):
    total = db.execute('SELECT count(*) FROM turns WHERE session=?',(session,)).fetchone()[0]
    questions = db.execute("SELECT question FROM turns WHERE session=? AND question NOT LIKE '/%' ORDER BY id DESC LIMIT 4",(session,))
    recent = ' · '.join(row[0][:70] for row in questions)
    todo = db.execute('SELECT count(*) FROM work WHERE session=? AND done=0',(session,)).fetchone()[0]
    return f'{total} turns · {todo} open items'+('\nRecent requests: '+recent if recent else '')


def recall(path,session,text):
    if text.startswith('/history ') or text=='/summary':
        with connect(path) as db:
            if text=='/summary':
                return summary(db,session)
            return '\n'.join(f'{q[:140]} → {a[:240]}' for _,q,a in search(db,session,text[9:],3)) or 'No matching conversations.'


def snapshot(db,session):
    result = {'format':'grove-session-1','session':session}
    for table,fields in FIELDS.items():
        result[table] = db.execute(f'SELECT {fields} FROM {table} WHERE session=? ORDER BY rowid',(session,)).fetchall()
    return result


def restore(db,session,data):
    if not isinstance(data, dict) or data.get('format')!='grove-session-1':
        raise ValueError('Expected a Grove session backup')
    for table, fields in FIELDS.items():
        rows = data.get(table)
        if not isinstance(rows, list) or len(rows) > 100000:
            raise ValueError('Invalid backup table: ' + table)
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) != len(fields.split(',')):
                raise ValueError('Invalid record in ' + table)
            for field, value in zip(fields.split(','), row):
                if field == 'done':
                    valid = type(value) is int and value in (0, 1)
                elif field == 'due':
                    valid = value is None or isinstance(value, str)
                    if isinstance(value, str):
                        try:
                            reminder_time(value)
                        except ValueError:
                            valid = False
                else:
                    valid = isinstance(value, str) and len(value) <= 1000000
                if not valid:
                    raise ValueError('Invalid ' + table + '.' + field)
    for table,fields in FIELDS.items():
        if db.execute(f'SELECT 1 FROM {table} WHERE session=?',(session,)).fetchone():
            raise ValueError('Restore into a new, empty project')
        for row in data[table]:
            if len(row)!=len(fields.split(',')):
                raise ValueError('Invalid record')
            placeholders = ','.join('?' for _ in range(len(row)+1))
            db.execute(f'INSERT INTO {table}(session,{fields}) VALUES({placeholders})',(session,*row))


def project(path, session, req):
    with connect(path) as db:
        action = req.get('action','project')
        if action=='backup':
            return snapshot(db,session)
        if action=='restore':
            restore(db,session,req['data'])
        if action in ('saveEntry','removeEntry'):
            table = req['table']
            if table not in ('notes','facts','preferences'):
                raise ValueError('Unknown entry category')
            title = req['title'].strip()
            # Coach IDs are case-sensitive opaque keys, including existing IDs.
            if not (table == 'notes' and title.startswith('grove-coach/')):
                title = title.casefold()
            if not title:
                raise ValueError('Enter a name')
            key = FIELDS[table].split(',')[0]
            if action=='removeEntry':
                db.execute(f'DELETE FROM {table} WHERE session=? AND {key}=?',(session,title))
            else:
                body = req['body'].strip()
                if not body:
                    raise ValueError('Enter a value')
                db.execute(f'INSERT OR REPLACE INTO {table} VALUES(?,?,?)',(session,title,body))
        if action=='addTask':
            body = req['body'].strip()
            if not body:
                raise ValueError('Enter a task')
            due = reminder_time(req['due']) if req.get('due') else None
            db.execute('INSERT INTO work(session,body,due) VALUES(?,?,?)',(session,body,due))
        if action=='toggleTask':
            if 'done' in req:
                if type(req['done']) is not bool:
                    raise ValueError('Task state must be true or false')
                db.execute('UPDATE work SET done=? WHERE session=? AND id=?', (int(req['done']),session,req['id']))
            else:
                # Compatibility with older clients. New clients send desired state.
                db.execute('UPDATE work SET done=1-done WHERE session=? AND id=?',(session,req['id']))
        if action=='removeTurn':
            db.execute('DELETE FROM turns WHERE session=? AND id=?',(session,req['id']))
        entries = {t:db.execute(f'SELECT {FIELDS[t]} FROM {t} WHERE session=? ORDER BY 1',(session,)).fetchall()
                   for t in ('notes','facts','preferences')}
        tasks = db.execute('SELECT id,body,due,done FROM work WHERE session=? ORDER BY done,due,id',(session,)).fetchall()
        return dict(summary=summary(db,session),tasks=tasks,entries=entries,results=search(db,session,req.get('query','')))


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['backup','restore'])
    parser.add_argument('session')
    parser.add_argument('file',type=Path)
    parser.add_argument('--database',type=Path,default=Path('assistant.db'))
    args = parser.parse_args()
    if args.action=='backup':
        with connect(args.database) as db, args.file.open('x',encoding='utf8') as out:
            json.dump(snapshot(db,args.session),out,ensure_ascii=False)
    else:
        with connect(args.database) as db:
            restore(db,args.session,json.loads(args.file.read_text(encoding='utf8')))
