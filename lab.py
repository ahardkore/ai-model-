"""Deterministic model-only quality checks, without tools, retrieval, or history DB."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from diagnostics import rss
from hardware import report
from worker import Worker


def evaluate(path, cases, length=64):
    started = perf_counter()
    if str(path).endswith('.grove'):
        engine = Worker(path,length)
        pid = engine.proc.pid
    else:
        from tiny import Engine
        import os
        engine = Engine(path)
        pid = os.getpid()
    startup = perf_counter()-started
    rows = []
    categories = {}
    try:
        for case in cases:
            text = case['prompt']
            recent = case.get('history',[])
            if engine.chat:
                from dialogue import prompt
                query = prompt(text,list(reversed(recent)))
            else:
                query = ''.join(f'User: {q}\nPi: {a}\n' for q,a in recent)+text
            start = perf_counter()
            try:
                generated = engine.generate(query,length) if isinstance(engine,Worker) else engine.generate(query,length,0)
                answer = generated[len(query):].strip()
                passed = answer in case['accept']
            except ValueError as exc:
                answer,passed = str(exc),False
            elapsed = perf_counter()-start
            category = case['category']
            group = categories.setdefault(category,dict(correct=0,total=0))
            group['correct'] += int(passed)
            group['total'] += 1
            rows.append(dict(**case,response=answer,passed=passed,seconds=elapsed))
        return dict(model=str(path),startup_seconds=startup,rss_mib=rss(pid),
                    median_seconds=median(row['seconds'] for row in rows),
                    passed=sum(row['passed'] for row in rows),total=len(rows),categories=categories,results=rows)
    finally:
        if isinstance(engine,Worker):
            engine.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('models',nargs='+',type=Path)
    parser.add_argument('--suite',type=Path,default=Path(__file__).with_name('evaluation.jsonl'))
    parser.add_argument('--length',type=int,default=64)
    args=parser.parse_args()
    cases=[json.loads(line) for line in args.suite.read_text(encoding='utf8').splitlines() if line.strip()]
    if not cases or args.length<1:
        parser.error('Provide cases and a positive generation length')
    print(json.dumps(dict(device=report(),runs=[evaluate(p,cases,args.length) for p in args.models]),indent=2,ensure_ascii=False))
