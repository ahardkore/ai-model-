"""Session-scoped, explicit assistant tools. No model-generated commands."""
import ast
from contextlib import closing
from datetime import datetime
import json
import math
import operator
import sqlite3


USAGE = {
    'echo':'/echo text', 'reverse':'/reverse text', 'upper':'/upper text', 'lower':'/lower text',
    'calc': '/calc (18 + 6) * 3', 'plan': '/plan buy parts | assemble | test',
    'tasks': '/tasks', 'done': '/done 1', 'note': '/note topic = project notes',
    'read': '/read topic', 'remind': '/remind 2027-01-01 12:30 message',
    'agenda': '/agenda', 'activity': '/activity', 'device': '/device',
}


def calculate(expression):
    ops = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
           ast.Div:operator.truediv, ast.Mod:operator.mod, ast.Pow:math.pow,
           ast.FloorDiv:operator.floordiv}
    def visit(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            return float(node.value)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            return (-1 if isinstance(node.op,ast.USub) else 1)*visit(node.operand)
        if isinstance(node,ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](visit(node.left),visit(node.right))
        raise ValueError('Use arithmetic expressions only')
    try:
        result = visit(ast.parse(expression,mode='eval').body)
        if not math.isfinite(result):
            raise ValueError('Non-finite result')
        return format(result,'.15g')
    except (SyntaxError, ArithmeticError, RecursionError) as exc:
        raise ValueError('Invalid arithmetic expression') from exc


def invoke(path, session, text, config):
    if not text.startswith('/'):
        return None
    name, _, arg = text[1:].partition(' ')
    if name == 'tool':
        request = json.loads(arg)
        if not isinstance(request,dict) or not isinstance(request.get('name'),str):
            raise ValueError('Expected a tool name and argument')
        name, arg = request['name'], str(request.get('argument',''))
    name, arg = name.lower(), arg.strip()
    enabled = config.get('tools', USAGE)
    if name == 'tools':
        return 'Tools', '\n'.join(example for key,example in USAGE.items() if key in enabled)
    if name not in USAGE or name not in enabled:
        return None
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY, session TEXT, body TEXT, due TEXT, done INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE IF NOT EXISTS notes(session TEXT, title TEXT, body TEXT, PRIMARY KEY(session,title))')
        db.execute('CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY, session TEXT, stamp TEXT, command TEXT)')
        if name=='calc':
            answer = calculate(arg)
        elif name in ('echo','reverse','upper','lower'):
            if not arg:
                raise ValueError(USAGE[name])
            answer={'echo':arg,'reverse':arg[::-1],'upper':arg.upper(),'lower':arg.lower()}[name]
        elif name=='device':
            from hardware import report
            answer = json.dumps(report(),indent=2)
        elif name=='plan':
            steps = [s.strip() for s in arg.split('|') if s.strip()]
            if not steps:
                raise ValueError(USAGE[name])
            lines = []
            for step in steps:
                item = db.execute('INSERT INTO work(session,body) VALUES(?,?)',(session,step))
                lines.append(f'{item.lastrowid}. {step}')
            answer = '\n'.join(lines)
        elif name=='remind':
            due = datetime.strptime(arg[:16],'%Y-%m-%d %H:%M').strftime('%Y-%m-%d %H:%M')
            if not arg[16:].strip():
                raise ValueError(USAGE[name])
            item = db.execute('INSERT INTO work(session,body,due) VALUES(?,?,?)',(session,arg[16:].strip(),due))
            answer = f'Reminder {item.lastrowid} scheduled for {due} (device time).'
        elif name in ('tasks','agenda'):
            rows = db.execute('SELECT id,body,due FROM work WHERE session=? AND done=0 ORDER BY due,id',(session,))
            now = datetime.now().strftime('%Y-%m-%d %H:%M')
            lines = []
            for idx,body,due in rows:
                if name=='agenda' and not due:
                    continue
                tag = ('DUE · ' if due <= now else '')+due+' · ' if due else ''
                lines.append(f'{idx}. {tag}{body}')
            answer = '\n'.join(lines) or 'Nothing pending.'
        elif name=='done':
            changed = db.execute('UPDATE work SET done=1 WHERE session=? AND id=? AND done=0',(session,int(arg)))
            answer = 'Completed.' if changed.rowcount else 'No matching open item.'
        elif name=='note':
            title,_,body = arg.partition('=')
            if not title.strip() or not body.strip():
                raise ValueError(USAGE[name])
            db.execute('INSERT OR REPLACE INTO notes VALUES(?,?,?)',(session,title.strip().casefold(),body.strip()))
            answer = 'Note saved.'
        elif name=='read':
            row = db.execute('SELECT body FROM notes WHERE session=? AND title=?',(session,arg.casefold())).fetchone()
            answer = row[0] if row else 'Note not found.'
        else:
            rows = db.execute('SELECT stamp,command FROM activity WHERE session=? ORDER BY id DESC LIMIT 12',(session,))
            answer = '\n'.join(f'{stamp} · {cmd}' for stamp,cmd in rows) or 'No prior activity.'
        db.execute('INSERT INTO activity(session,stamp,command) VALUES(?,?,?)',(session,datetime.now().isoformat(timespec='seconds'),text))
    return name.title(), answer


def due_reminders(path, session):
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='work'").fetchone():
            return []
        rows = db.execute('SELECT id,body FROM work WHERE session=? AND done=0 AND due<=? ORDER BY due',
                          (session, datetime.now().strftime('%Y-%m-%d %H:%M')))
        return [f'{idx}. {body}' for idx,body in rows]
