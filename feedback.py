"""Export only explicitly taught answers, never full session history."""
import argparse
import json
from contextlib import closing
from pathlib import Path
import sqlite3


def export(database, session, output):
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows = db.execute('SELECT question,answer FROM facts WHERE session=? ORDER BY question',(session,)).fetchall()
    with output.open('x',encoding='utf8') as file:
        for q,a in rows:
            print(json.dumps(dict(user=q,assistant=a),ensure_ascii=False),file=file)
    return len(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session')
    parser.add_argument('output',type=Path)
    parser.add_argument('--database',type=Path,default=Path('assistant.db'))
    args=parser.parse_args()
    print(export(args.database,args.session,args.output),'corrections exported')
