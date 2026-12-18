"""Normalize local teacher examples and audit origin, overlap and conflicts."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from dialogue import format_records


def normalize(row):
    if 'messages' in row:
        messages=row['messages']
    else:
        question=row.get('instruction',row.get('prompt',row.get('user')))
        if row.get('input'):
            question+='\n'+row['input']
        answer=row.get('output',row.get('response',row.get('assistant')))
        messages=[dict(role='user',content=question),dict(role='assistant',content=answer)]
    # Use the same structural checks as the streaming trainer.
    format_records(json.dumps(dict(messages=messages)))
    return [{'role':m['role'],'content':m['content'].strip()} for m in messages]


def audit(inputs,destination):
    groups=defaultdict(dict)
    issues=[]
    counts=Counter()
    files=[]
    for path in inputs:
        with path.open('rb') as raw:
            digest=hashlib.file_digest(raw,'sha256').hexdigest()
        files.append(dict(file=path.name,sha256=digest))
        with path.open(encoding='utf8') as stream:
            for line_number,line in enumerate(stream,1):
                if not line.strip():
                    continue
                counts['read']+=1
                origin=dict(file=path.name,sha256=digest,line=line_number)
                try:
                    row=json.loads(line)
                    messages=normalize(row)
                except (KeyError,TypeError,ValueError,AttributeError) as error:
                    issues.append(dict(**origin,error=str(error)))
                    counts['malformed']+=1
                    continue
                origin['source']=row.get('source',row.get('teacher','unspecified'))
                key=tuple((m['role'],' '.join(m['content'].casefold().split())) for m in messages[:-1])
                answer=messages[-1]['content']
                if answer in groups[key]:
                    counts['duplicate']+=1
                    groups[key][answer]['origins'].append(origin)
                    continue
                flags=[]
                if answer.casefold()==messages[-2]['content'].casefold():
                    flags.append('echo')
                if len(answer)>30 and len(set(answer))<5:
                    flags.append('low diversity')
                groups[key][answer]=dict(messages=messages,origins=[origin],flags=flags)
    destination.mkdir(parents=True,exist_ok=False)
    with (destination/'train.jsonl').open('w',encoding='utf8') as out:
        for alternatives in groups.values():
            conflict=len(alternatives)>1
            if conflict:
                issues.append(dict(conflicting_answers=list(alternatives),origins=[r['origins'] for r in alternatives.values()]))
                counts['conflicting_prompts']+=1
            for row in alternatives.values():
                if conflict:
                    row['flags'].append('different answers')
                row['quality_hint']=round(1-.25*len(row['flags']),2)
                counts['written']+=1
                print(json.dumps(row,ensure_ascii=False),file=out)
    (destination/'audit.json').write_text(json.dumps(dict(counts=counts,files=files,issues=issues),indent=2)+'\n')
    return dict(counts)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('inputs',type=Path,nargs='+')
    args=parser.parse_args()
    print(audit(args.inputs,args.output))
