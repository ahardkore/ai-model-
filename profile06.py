"""Portable warm extraction timing for the target Pi; no dataset download."""
import json
import resource
from statistics import median
from time import perf_counter
from hardware import report
from extract06 import select,MODEL

if __name__=='__main__':
    body='The experiment was conducted by Ada Lovelace in 1843.'
    question='Who conducted the experiment?'
    start=perf_counter()
    select(body,question)
    result=dict(device=report(),model_bytes=MODEL.stat().st_size,first_call_ms=(perf_counter()-start)*1000,runs=[])
    for n in (0,10,40):
        text='A manuscript described the design of a mechanical engine. '*n+body
        times=[]
        for i in range(30):
            start=perf_counter()
            answer=select(text,question)[0]
            times.append(1000*(perf_counter()-start))
        result['runs'].append(dict(chars=len(text),median_ms=median(times),answer=answer))
    result['process_peak_rss_kib_linux']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(result,indent=2))
