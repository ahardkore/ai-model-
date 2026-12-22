"""Synthetic validation-work benchmark; no datasets, downloads or trained claims.

Run on the target Pi: python benchmark_low_cpu.py --tokens 32768 --budget 4096
Numbers are local wall time, not a promise about real workloads or accuracy.
"""
from cpu_policy import configure_cpu_threads
configure_cpu_threads()
import argparse
import json
from time import perf_counter
import numpy as np
from tiny import initialize, evaluate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tokens',type=int,default=32768)
    parser.add_argument('--budget',type=int,default=4096)
    parser.add_argument('--repeats',type=int,default=3)
    args=parser.parse_args()
    if not 64 <= args.tokens <= 1048576 or not 1 <= args.budget <= args.tokens or not 1 <= args.repeats <= 20:
        parser.error('Use tokens 64–1048576, budget 1–tokens, repeats 1–20')
    rng=np.random.default_rng(42)
    weights=initialize('abcd',8,64,rng)
    ids=rng.integers(0,4,args.tokens+1)
    results={}
    for name,budget in [('full',0),('sampled',args.budget)]:
        times=[]
        for _ in range(args.repeats):
            start=perf_counter()
            loss=float(evaluate(weights,ids,heads=2,max_tokens=budget))
            times.append(perf_counter()-start)
        results[name]=dict(mean_seconds=sum(times)/len(times),loss=loss,target_token_budget=budget or args.tokens)
    print(json.dumps(dict(synthetic=True,context=64,holdout_targets=args.tokens,results=results),indent=2))


if __name__=='__main__':
    main()
