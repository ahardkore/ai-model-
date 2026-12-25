"""Deterministic reasoning regression evaluation; no downloads or model calls.

Run: python reasoning_eval.py [--output report.json]
This is a small functional benchmark, not a general intelligence score.
"""
import argparse
import json
from reasoning_tools import evaluate_cases

CASES = {
    'arithmetic': {'question':'calculate (18+6)*3','expected':'72'},
    'division': {'question':'calculate 10/4','expected':'2.5'},
    'length': {'question':'convert 125 cm to m','expected':'1.25 m'},
    'mass': {'question':'convert 1 kg to g','expected':'1000 g'},
    'time': {'question':'convert 2 h to min','expected':'120 min'},
    'ambiguity': {'question':'convert 10 to kg','expected':'What is the source unit? For example: convert 10 cm to m.'},
    'dimension': {'question':'convert 10 m to kg','expected':'Those units measure different dimensions. Which quantity and compatible units do you mean?'},
}


def run():
    cases={key:dict(value,approved=True) for key,value in CASES.items()}
    results=evaluate_cases(cases)
    from logic_reasoning import answer
    probes = [
        ('multistep','/reason fact: a; if a then b; if b then c; query: c','Supported by'),
        ('missing-evidence','/reason if a then b; query: b','Unknown:'),
        ('conflicting-evidence','/reason fact: a; fact: not a; query: a','Both the query'),
        ('conjunction','/reason fact: a; if a and b then c; query: c','Unknown:'),
    ]
    for key,question,prefix in probes:
        actual=answer(question)
        status='pass' if actual.splitlines()[1].startswith(prefix) else 'fail'
        results.append(dict(id=key,status=status,actual=actual,expected='Status starts with '+prefix))
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from knowledge import rebuild
    from reasoning_tools import evidence_report
    with TemporaryDirectory() as folder:
        root=Path(folder); docs=root/'docs'; docs.mkdir()
        (docs/'reference.md').write_text('The automobile has four wheels.',encoding='utf8')
        (docs/'distractor.md').write_text('A car is parked outside. The car is blue. The car is old.',encoding='utf8')
        (docs/'voltage.md').write_text('Battery voltage is 5 V.\n\nThe battery voltage is 12 V.',encoding='utf8')
        index=root/'index.db'; rebuild(docs,index)
        actual=evidence_report({'index':str(index)},'car wheels')
        status='pass' if '[S1] reference.md' in actual and 'automobile has four wheels' in actual else 'fail'
        results.append(dict(id='document-paraphrase-citation',status=status,actual=actual,expected='Quoted source and citation'))
        actual=evidence_report({'index':str(index)},'battery voltage')
        status='pass' if 'Possible disagreement' in actual and '5 V [S1]' in actual and '12 V [S2]' in actual else 'fail'
        results.append(dict(id='document-conflict-sources',status=status,actual=actual,expected='Conflict with source labels'))
        actual=evidence_report({'index':str(index)},'voltage quantumunicorn')
        status='pass' if 'No excerpt matched every query term' in actual and 'not a verified answer' in actual else 'fail'
        results.append(dict(id='document-partial-evidence',status=status,actual=actual,expected='Partial evidence explicitly disclosed'))
        actual=evidence_report({'index':str(index)},'quantumunicorn')
        status='pass' if 'No matching indexed passages' in actual and 'no answer is established' in actual else 'fail'
        results.append(dict(id='document-abstention',status=status,actual=actual,expected='No unsupported answer'))
    return dict(scope='Deterministic tools, logic and indexed retrieval; no model quality score',
                passed=sum(row['status']=='pass' for row in results),total=len(results),results=results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output')
    parser.add_argument('--autonomy-state',default='grove-data/improvement',
                        help='Private deduplicated failure metadata, never case text or output')
    args=parser.parse_args()
    report=run(); rendered=json.dumps(report,indent=2)
    from autonomy_store import Store,digest
    store=Store(args.autonomy_state)
    for row in report['results']:
        if row['status']!='pass':
            store.failure('evaluation:'+digest(row['id'])[:20],1,digest(CASES),origin='reasoning_eval')
    if args.output:
        from pathlib import Path
        Path(args.output).write_text(rendered+'\n',encoding='utf8')
    print(rendered)
    raise SystemExit(0 if report['passed']==report['total'] else 1)
