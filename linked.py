"""Trace named relations and generate grounded multi-source dialogue examples."""
import re


def chain(db,session,expression):
    entity,*steps=[part.strip() for part in expression.split('>')]
    if not entity or not 1<=len(steps)<=6:
        return 'Use /trace Mira > -builder > location (up to six steps).'
    from book_graph import lookup
    paths=[(entity,[])]
    for step in steps:
        next_paths=[]
        for node,trail in paths:
            for target,name,seq,evidence in lookup(db,session,node,step.lstrip('-').lower(),step.startswith('-')):
                next_paths.append((target,trail+[f'[{name} #{seq}] {evidence}']))
        paths=next_paths[:12]
        if not paths:
            return f'No indexed link for {step}.'
    return '\n\n'.join(value+'\n'+'\n'.join(trail) for value,trail in paths)


def examples(db,session):
    from book_graph import ensure
    ensure(db,session)
    sql='''SELECT a.value,a.subject,a.relation,b.value,c.name,a.seq,a.evidence,d.name,b.seq,b.evidence
           FROM edges a JOIN edges b ON a.session=b.session AND a.subject=b.subject
           JOIN books c ON c.id=a.book JOIN books d ON d.id=b.book
           WHERE a.session=? AND a.book!=b.book AND b.relation='location'
           AND a.relation IN ('builder','designer','creator','founder','inventor')
           ORDER BY a.rowid,b.rowid'''
    verbs={'builder':'built','designer':'designed','creator':'created','founder':'founded','inventor':'invented'}
    for actor,obj,role,place,first,i,s,second,j,t in db.execute(sql,(session,)):
        yield dict(user=f'Where is the project {actor} {verbs[role]}?',assistant=place,
                   via=obj,source=[f'{first} #{i}',f'{second} #{j}'],evidence=[s,t])


def steps(db,session,number):
    if not number.isdecimal():
        return 'Use /steps BOOK_NUMBER'
    result=[]
    for seq,body in db.execute('SELECT seq,body FROM book_text WHERE session=? AND book=? ORDER BY rowid',(session,int(number))):
        for line in body.splitlines():
            if re.match(r'^\s*(?:(?:step\s+)?\d+[.)\-:]|first,|next,|then,|finally,)',line,re.I):
                result.append(f'#{seq} {line.strip()}')
                if len(result)==30:
                    return '\n'.join(result)+'\nShowing first 30 steps.'
    return '\n'.join(result) or 'No numbered instructions found.'
