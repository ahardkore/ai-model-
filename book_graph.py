"""Derived library index. No external services or neural weights required."""
from collections import Counter
import re
import reader

HEADING=re.compile(r'^(?:#{1,6}\s+.+|(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b.*)$',re.I)
VERBS={'built':'builder','constructed':'builder','designed':'designer','founded':'founder',
       'invented':'inventor','created':'creator','wrote':'author','authored':'author'}
ACTION='|'.join(VERBS)


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS chapters(session TEXT,book INTEGER,idx INTEGER,
        title TEXT,first INTEGER,last INTEGER,summary TEXT,PRIMARY KEY(session,book,idx))''')
    db.execute('''CREATE TABLE IF NOT EXISTS edges(session TEXT,book INTEGER,seq INTEGER,
        subject TEXT COLLATE NOCASE,relation TEXT,value TEXT COLLATE NOCASE,evidence TEXT)''')
    db.execute('CREATE INDEX IF NOT EXISTS forward_edge ON edges(session,subject,relation)')
    db.execute('CREATE INDEX IF NOT EXISTS reverse_edge ON edges(session,value,relation)')
    db.execute('CREATE INDEX IF NOT EXISTS edge_book ON edges(session,book)')


def relations(sentence):
    s=sentence.rstrip('.!?')
    passive=re.fullmatch(rf'(.+?) was ({ACTION}) by (.+?)(?: in (\d{{4}}))?',s,re.I)
    active=re.fullmatch(rf'(.+?) ({ACTION}) (.+?)(?: in (\d{{4}}))?',s,re.I)
    if passive or active:
        if passive:
            obj,verb,person,year=passive.groups()
        else:
            person,verb,obj,year=active.groups()
        role=VERBS[verb.lower()]
        yield obj,role,person
        if year:
            yield obj,role+' year',year
    elif m:=re.fullmatch(r'(.+?) (?:is|was) (?:located |based |situated )?(?:in|at) (.+)',s,re.I):
        yield m[1],'location',m[2]
    elif m:=re.fullmatch(r'(.+?) (?:uses|requires|needs) (.+)',s,re.I):
        yield m[1],'resource',m[2]


def index(db,session,book):
    schema(db)
    chapter=0
    title=None
    first=last=0
    candidates=[]
    seen=set()
    previous=None
    actor=obj=None
    antecedent=None

    def flush():
        if not chapter:
            return
        # Choose representative original sentences by chapter term frequency.
        counts=Counter(w for _,_,words in candidates for w in words)
        def score(item):
            words=item[2]
            return sum(counts[w] for w in words)/max(1,len(words))**.5
        selected=sorted(candidates,key=score,reverse=True)[:3]
        summary='\n'.join(f'#{seq} {text}' for seq,text,_ in sorted(selected,key=lambda x:x[0]))
        db.execute('INSERT INTO chapters VALUES(?,?,?,?,?,?,?)',
                   (session,book,chapter,title,first,last,summary or "No extractable sentences."))
        candidates.clear()
        seen.clear()

    for seq,label,body in db.execute('SELECT seq,label,body FROM book_text WHERE session=? AND book=? ORDER BY rowid',(session,book)):
        for line in body.splitlines():
            line=line.strip()
            if not line:
                continue
            heading=len(line)<=120 and HEADING.fullmatch(line)
            if heading or label!=previous or seq-first>=20:
                flush()
                actor=obj=antecedent=None
                chapter+=1
                title=line.lstrip('# ') if heading else (label if label not in ('text','body') else f'Section {chapter}')
                first=seq
                previous=label
            last=seq
            if heading:
                continue
            for sentence in reader.sentences(line):
                if len(sentence)>600:
                    sentence=sentence[:597]+'…'
                words=reader.tokens(sentence)
                if words and sentence not in seen:
                    candidates.append((seq,sentence,words))
                    seen.add(sentence)
                # Resolve only adjacent references within the same passage.
                resolved=sentence
                evidence=sentence
                depth=0
                if antecedent and antecedent[0]==seq and antecedent[2]<2:
                    for pattern,entity in [(r'^(?:She|He) ',actor),(r'^It ',obj)]:
                        if entity and re.match(pattern,sentence):
                            resolved=entity+' '+sentence.split(' ',1)[1]
                            evidence=antecedent[1]+' '+sentence
                            depth=antecedent[2]+1
                            break
                actor=obj=antecedent=None
                if re.match(r'^(She|He|It) ',resolved):
                    continue
                for subject,relation,value in relations(resolved):
                    if relation in VERBS.values():
                        actor,obj=value,subject
                    elif relation=='location':
                        obj=subject
                    antecedent=(seq,evidence,depth)
                    db.execute('INSERT INTO edges VALUES (?,?,?,?,?,?,?)',
                               (session,book,seq,subject,relation,value,evidence))
    flush()
    # A metadata marker also covers files with no prose or recognized relations.
    db.execute("INSERT INTO chapters VALUES(?,?,0,'v2',0,0,'')",(session,book))


def ensure(db,session):
    schema(db)
    missing=db.execute('''SELECT id FROM books b WHERE session=? AND NOT EXISTS
        (SELECT 1 FROM chapters c WHERE c.session=b.session AND c.book=b.id AND idx=0 AND title='v2')''',(session,)).fetchall()
    for book, in missing:
        for table in ('chapters','edges'):
            db.execute(f'DELETE FROM {table} WHERE session=? AND book=?',(session,book))
        index(db,session,book)


def browse(db,session,cmd,arg):
    if cmd in ('/outline','/digest'):
        if not re.fullmatch(r'\d+(?: +\d+)?',arg):
            return f'Use {cmd} BOOK_NUMBER [SECTION_NUMBER]'
        ensure(db,session)
        fields=list(map(int,arg.split()))
        rows=db.execute('''SELECT c.idx,c.title,c.first,c.last,c.summary,b.name FROM chapters c
            JOIN books b ON b.id=c.book WHERE c.session=? AND c.book=? AND idx>=? ORDER BY idx LIMIT 21''',
            (session,fields[0],fields[1] if len(fields)>1 else 1)).fetchall()
        if not rows or (len(fields)>1 and rows[0][0]!=fields[1]):
            return 'Book or section not found.'
        limit=20 if cmd=='/outline' else (1 if len(fields)>1 else 5)
        lines=[rows[0][5]]
        for idx,title,start,end,summary,_ in rows[:limit]:
            lines.append(f'{idx}. {title} [#{start}–{end}]')
            if cmd=='/digest':
                lines.append(summary)
        if len(rows)>limit:
            lines.append(f'Next: {cmd} {fields[0]} {rows[limit][0]}')
        return '\n'.join(lines)
    ensure(db,session)
    if cmd in ('/trace','/steps'):
        import linked
        return (linked.chain if cmd=='/trace' else linked.steps)(db,session,arg)
    if cmd=='/conflicts':
        topics=db.execute('''SELECT subject,relation FROM edges WHERE session=? AND (?='' OR subject=?)
            GROUP BY subject,relation HAVING COUNT(DISTINCT value)>1 LIMIT 10''',(session,arg,arg)).fetchall()
        return '\n'.join(f'{s} · {r}\n'+format_rows(lookup(db,session,s,r)) for s,r in topics) or 'No differing values indexed.'
    if cmd=='/timeline':
        rows=db.execute('''SELECT e.value||' · '||e.subject,b.name,e.seq,e.evidence FROM edges e JOIN books b ON b.id=e.book
            WHERE e.session=? AND e.relation LIKE '% year' AND (?='' OR e.subject=?) ORDER BY e.value LIMIT 30''',
            (session,arg,arg)).fetchall()
        return format_rows(rows) or 'No dated events indexed.'
    return solve(db,session,arg) or 'No matching relationship indexed.'


def lookup(db,session,entity,relation,reverse=False):
    key,result=('value','subject') if reverse else ('subject','value')
    return db.execute(f'''SELECT e.{result},b.name,e.seq,e.evidence FROM edges e JOIN books b ON b.id=e.book
        WHERE e.session=? AND e.{key}=? AND e.relation=? GROUP BY e.{result} ORDER BY MIN(e.rowid) LIMIT 8''',
        (session,entity,relation)).fetchall()


def format_rows(rows):
    return '\n'.join(f'{value} [{name} #{seq}] {sentence}' for value,name,seq,sentence in rows)


def solve(db,session,question):
    q=question.strip().rstrip('?.!')
    join=re.fullmatch(rf'where (?:is|was) (?:the )?(?:project|site|device|station|bridge|building|plant|thing) (?:that )?(.+?) ({ACTION})',q,re.I)
    actor=re.fullmatch(rf'who ({ACTION}) (.+)',q,re.I)
    location=re.fullmatch(r'where (?:is|was) (.+?)(?: located| situated| based)?',q,re.I)
    year=re.fullmatch(rf'(?:when|what year) was (.+?) ({ACTION})',q,re.I)
    if not (actor or location or year):
        return None
    ensure(db,session)
    if join:
        lines=[]
        for obj,name,seq,s in lookup(db,session,join[1],VERBS[join[2].lower()],True):
            for v,n,i,t in lookup(db,session,obj,'location'):
                lines.append(f'{v} — {obj}\n[{name} #{seq}] {s}\n[{n} #{i}] {t}')
        return '\n'.join(lines) or None
    if actor:
        entity,rel=actor[2],VERBS[actor[1].lower()]
    elif year:
        entity,rel=year[1],VERBS[year[2].lower()]+' year'
    else:
        entity,rel=location[1],'location'
    rows=lookup(db,session,entity,rel)
    if rows:
        return ('Multiple source values:\n' if len(rows)>1 else '')+format_rows(rows)
