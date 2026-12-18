"""Session-local project records, searchable history and portable snapshots."""
from contextlib import contextmanager, closing
from datetime import datetime
import heapq
import re
import sqlite3

FIELDS = {
    'turns': 'question,answer', 'facts': 'question,answer', 'notes': 'title,body',
    'work': 'body,due,done', 'activity': 'stamp,command', 'preferences': 'title,body',
}


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT);
            CREATE INDEX IF NOT EXISTS turns_project ON turns(session,id);
            CREATE TABLE IF NOT EXISTS facts(session TEXT,question TEXT,answer TEXT,PRIMARY KEY(session,question));
            CREATE TABLE IF NOT EXISTS notes(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));
            CREATE TABLE IF NOT EXISTS preferences(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));
            CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY,session TEXT,body TEXT,due TEXT,done INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY,session TEXT,stamp TEXT,command TEXT);
        ''')
        db.execute('BEGIN')
        yield db


def search(db, session, query, limit=20, skip=0):
    terms = set(re.findall(r'\w+',query.casefold()))
    rows = db.execute('SELECT id,question,answer FROM turns WHERE session=? ORDER BY id DESC LIMIT -1 OFFSET ?', (session,skip))
    if not terms:
        return rows.fetchmany(limit)
    def ranked():
        for idx,q,a in rows:
            if q.startswith(('/history','/summary')):
                continue
            score = sum(2 for term in terms if term in q.casefold()) + sum(1 for term in terms if term in a.casefold())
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
    if data.get('format')!='grove-session-1':
        raise ValueError('Expected a Grove session backup')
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
            title = req['title'].strip().casefold()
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
            due = datetime.fromisoformat(req['due']).strftime('%Y-%m-%d %H:%M') if req.get('due') else None
            db.execute('INSERT INTO work(session,body,due) VALUES(?,?,?)',(session,body,due))
        if action=='toggleTask':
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
