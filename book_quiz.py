"""Generate cited, source-derived practice questions without neural answer labels."""
from contextlib import closing
import json
import re
import reader
import sqlite3
from pathlib import Path
import books
from passage05 import variants


def questions(sentence):
    for pattern,question in [
        (r'(.+?) was born in (.+)', 'Where was {} born?'),
        (r'(.+?) (?:was|is) (?:written|authored) by (.+)', 'Who wrote {}?'),
        (r'(.+?) was (?:conducted|performed) by (.+?)(?: in \d{4})?', 'Who conducted {}?'),
        (r'(.+?) (?:moved|relocated) to (.+?)(?: in \d{4})?', 'Where did {} move?'),
        (r'(.+?) (?:consists of|comprises) (.+)', 'What does {} consist of?'),
        (r'(.+?) (?:is|was) known as (.+)', 'What is {} known as?')]:
        m=re.fullmatch(pattern,sentence.rstrip('.?!'),re.I)
        if m:
            yield question.format(m[1]),m[2]
            return
    for q,value,_ in books.pairs(sentence):
        yield q,value
        for alternate in variants(q):
            yield alternate,value


def generate(db,session,book):
    sql='''SELECT b.name,t.seq,t.label,t.body FROM book_text t JOIN books b ON b.id=t.book
           WHERE t.session=? AND b.session=? AND b.id=? ORDER BY t.rowid'''
    for name,seq,label,body in db.execute(sql,(session,session,book)):
        seen=set()
        for sentence in reader.sentences(body):
            if len(sentence)>600 or re.match(r'^(It|They|She|He) ',sentence):
                continue
            for q,a in questions(sentence):
                if (q,a) not in seen and a in sentence:
                    seen.add((q,a))
                    yield dict(user=q,assistant=a,evidence=sentence,source=f'{name} · {label} #{seq}')


def page(path,session,arg):
    if not re.fullmatch(r'\d+(?: +\d+)?',arg):
        return 'Use /quiz BOOK_NUMBER [FIRST_QUESTION]'
    numbers=list(map(int,arg.split()))
    book=numbers[0]
    start=max(1,numbers[1]) if len(numbers)>1 else 1
    lines=[]
    with closing(sqlite3.connect(path)) as db:
        books.init(db)
        for i,row in enumerate(generate(db,session,book),1):
            if i<start:
                continue
            if i>=start+5:
                lines.append(f'Next: /quiz {book} {i}')
                break
            lines.append(f"{i}. {row['user']}\n{row['assistant']} [{row['source']}]")
    return '\n'.join(lines) or 'No more questions for this book.'


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('book',type=int)
    p.add_argument('output',type=Path)
    p.add_argument('--db',default='assistant.db')
    p.add_argument('--session',default='default')
    args=p.parse_args()
    with closing(sqlite3.connect(args.db)) as db,args.output.open('x',encoding='utf8') as stream:
        for row in generate(db,args.session,args.book):
            print(json.dumps(row,ensure_ascii=False),file=stream)
