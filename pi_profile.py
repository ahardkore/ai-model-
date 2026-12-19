"""Compare warm latency on matched requests. Include cold load and process high water."""
import argparse,json,os
from pathlib import Path
from statistics import median
from time import perf_counter
from benchmark_native import sensors
from hardware import report
from worker import Worker


def profile(path,threads):
    os.environ['OMP_NUM_THREADS']=str(threads)
    os.environ['GROVE_ROLLING']='0'
    start=perf_counter()
    worker=Worker(path,16)
    startup=perf_counter()-start
    try:
        prompts=['Hello','What is RAM?','In brief, describe a CPU.','Which Linux command can list files?']
        if path.name.endswith('v0.5.grove'):
            prompts=['A is red. B is blue. Color of A?', 'A has tag 2. B has tag 5. Tag of B?',
                     'A is in Bern. B is in Lima. Where is A?', 'A opened in 1992. B opened in 1994. When did B open?']
        answers=[]
        times=[]
        for i in range(6):
            for prompt in prompts:
                start=perf_counter()
                reply=worker.generate(prompt,16)[len(prompt):]
                if i:
                    times.append((perf_counter()-start)*1000)
                else:
                    answers.append(reply)
        return dict(model=path.name,threads=threads,startup_ms=startup*1000,median_ms=median(times),
                    prompts=prompts,answers=answers,measurements_ms=times,**sensors(worker.proc.pid))
    finally:
        worker.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--threads',type=int,nargs='+',default=[1,2,4])
    parser.add_argument('--version',choices=['v0.4','v0.5'],default='v0.4')
    args=parser.parse_args()
    if min(args.threads)<1:
        parser.error('positive thread counts required')
    print(json.dumps(dict(device=report(),runs=[profile(p,t) for p in sorted(Path('models').glob('*-'+args.version+'.grove'))
                                                for t in args.threads]),indent=2))
