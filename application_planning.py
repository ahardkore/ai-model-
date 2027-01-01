"""Bounded public application plans; no commands, execution, or deployment."""
import json
import re

from coding_skills import guidance as coding_guidance, contextual as contextual_skills


def validate_plan(data):
    from application_projects import validate_files
    if not isinstance(data,dict):raise ValueError('Application plan must be an object')
    rows=data.get('files')
    if not isinstance(rows,list) or not 1<=len(rows)<=16:raise ValueError('Application plan must name one to sixteen files')
    files=[]
    names=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Invalid planned file')
        path,purpose=row.get('path'),row.get('purpose')
        if not isinstance(path,str) or path in names:raise ValueError('Planned paths must be unique text')
        if not isinstance(purpose,str) or not purpose.strip() or len(purpose)>240:raise ValueError('Each planned file needs a purpose up to 240 characters')
        files.append(dict(path=path,purpose=purpose));names.add(path)
    validate_files({row['path']:'{}\n' if row['path'].lower().endswith('.json') else '' for row in files})
    result=dict(files=files)
    for key,limit in (('summary',600),):
        value=data.get(key)
        if not isinstance(value,str) or not value.strip() or len(value)>limit:raise ValueError('Plan needs a summary up to 600 characters')
        result[key]=value
    for key in ('acceptance','limitations'):
        values=data.get(key)
        if not isinstance(values,list) or not 1<=len(values)<=5 or not all(isinstance(value,str) and value.strip() and len(value)<=300 for value in values):
            raise ValueError('Plan needs one to five '+key+' statements, up to 300 characters each')
        result[key]=list(values)
    return result


def propose(bot,model,kind,description):
    from application_projects import KINDS
    if kind not in KINDS:raise ValueError('Choose cli, utility or web')
    if not isinstance(description,str) or not description.strip() or len(description)>6000:raise ValueError('Describe the application in up to 6,000 characters')
    if model not in bot.cfg.get('models',{}):raise ValueError('Choose a configured coding model')
    location=bot.cfg['models'][model]
    if not isinstance(location,str) or not (location.startswith(('ollama:','cluster:','lamq:')) or location.endswith('.gguf')):
        raise ValueError('Planning needs a configured Ollama, LAMQ, cluster or GGUF chat model')
    policy=('Return only JSON: {"summary":"...","files":[{"path":"app.py","purpose":"..."}],'
            '"acceptance":["observable check"],"limitations":["known limit"]}. '
            'Plan a small complete application, not implementation code. Use 1-16 unique portable relative file paths, '
            'each purpose <=240 characters, summary <=600 characters, 1-5 acceptance and limitation statements each <=300 characters. '
            'Include a README with launch instructions, dependency manifest if needed, and meaningful Python unittest tests. '
            'Prefer Python standard-library CLI, utility or local-web projects. Do not select shell commands, install software or deploy. ' + coding_guidance('plan') +
            contextual_skills('plan',kind+' '+description))
    answer=bot._code_completion(model,location,policy,json.dumps(dict(kind=kind,description=description)),max_tokens=2048)
    if not isinstance(answer,str) or len(answer)>20000:raise ValueError('Model returned an oversized or invalid application plan')
    fenced=re.fullmatch(r'\s*```(?:json)?\s*\n(.*?)\n```\s*',answer,re.S|re.I)
    try:return validate_plan(json.loads(fenced.group(1) if fenced else answer))
    except (ValueError,TypeError,KeyError,RecursionError):raise ValueError('Model did not return a valid bounded application plan; retry or enter file paths manually') from None
