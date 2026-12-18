"""Score frozen fixtures. Keep both strict exact matches and normalized outcomes."""
from collections import Counter,defaultdict
import hashlib,json,re,statistics
from pathlib import Path
from lab import evaluate
from lab_hybrid import run
from hardware import report
from reasoning import plain
from curriculum_v3 import probes


def grade(case,answer):
    cat=case['category']
    text=answer.strip()
    if not text or text=='(empty completion)':
        return 'empty'
    if text in case['accept']:
        return 'correct'
    if cat in ('instructions','programming','pi','memory'):
        return 'miss'
    def normalize(s):
        s=' '.join(plain(s).split()).rstrip('.')
        s=re.sub(r'^(?:the answer is |the capital (?:of [\w ]+ )?is )','',s)
        return re.sub(r'(?<=\d)\s*(volts?|watts?|ohms?|v|w|ω)$',lambda m:' '+dict(v='v',w='w',ω='ohms')[m[1][0]] if m[1][0]!='o' else ' ohms',s)
    if cat=='troubleshooting':
        # Only the positive suggestion forms, not arbitrary keyword hits.
        if text.startswith('Check ') and re.search(r'\b'+re.escape(case['accept'][0])+r'\b',text,re.I):
            return 'keyword'
    expected={normalize(a) for a in case['accept']}
    if normalize(text) in expected:
        return 'correct'
    if cat in ('reading','electronics') and normalize(text) in {a.split()[0] for a in expected}:
        return 'missing_unit'
    return 'miss'


def score(cases,raw):
    groups=defaultdict(Counter)
    routes=defaultdict(Counter)
    summary=Counter()
    details=[]
    for case,row in zip(cases,raw['results'],strict=True):
        status=grade(case,row['response'])
        route=row.get('route','Generated')
        for group in (groups[case['category']],routes[route],summary):
            group[status]+=1
        details.append([row['response'],route,status,round(row['seconds']*1000,4)])
    return dict(outcomes=summary,strict=raw['passed'],categories=groups,routes=routes,
                median_ms=statistics.median(row['seconds'] for row in raw['results'])*1000,
                worker_rss_mib=raw.get('rss_mib')),details


def main():
    out=Path('releases/v0.4')
    fixture=Path('benchmark1000.jsonl')
    cases=[json.loads(line) for line in fixture.read_text().splitlines()]
    suite=[json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines()]
    results={}
    for model in sorted(Path('models').glob('Grove-*-v0.[1234].grove')):
        for mode in (['assistant','neural'] if model.name=='Grove-Lite-v0.4.grove' else ['neural']):
            fn=run if mode=='assistant' else evaluate
            raw=fn(model,cases)
            metrics,answers=score(cases,raw)
            metrics['lab_exact']=fn(model,suite)['passed']
            metrics['paraphrase_exact']=fn(model,list(probes()))['passed']
            key=model.stem+'-'+mode
            results[key]=metrics
            print(key,metrics['outcomes'],metrics['lab_exact'],metrics['paraphrase_exact'],round(metrics['median_ms'],3),flush=True)
            (out/(key+'.jsonl')).write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in answers))
    (out/'scores.json').write_text(json.dumps(dict(device=report(),benchmark_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(),results=results),indent=2)+'\n')

if __name__=='__main__':
    main()
