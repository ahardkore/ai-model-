"""Compare warm native requests and startup on the current Linux device."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from hardware import report
from worker import Worker


def sensors(pid):
    def sample(path, divisor):
        try:
            return int(path.read_text()) / divisor
        except (OSError,ValueError):
            return None
    paths = Path('/sys/class/hwmon').glob('hwmon*/power*_input')
    memory = Path(f'/proc/{pid}/status').read_text().splitlines()
    return dict(temperature_c=sample(Path('/sys/class/thermal/thermal_zone0/temp'),1000),
                rail_watts={str(p):sample(p,1e6) for p in paths},
                peak_rss_kib=next((int(s.split()[1]) for s in memory if s.startswith('VmHWM:')),None))


def benchmark(model, prompt, length, threads, rolling=False):
    os.environ['GROVE_ROLLING'] = str(int(rolling))
    os.environ['OMP_NUM_THREADS'] = str(threads)
    start = perf_counter()
    worker = Worker(model,length)
    startup = perf_counter()-start
    try:
        times = []
        before = sensors(worker.proc.pid)
        for _ in range(5):
            start = perf_counter()
            result = worker.generate(prompt,length)[len(prompt):]
            times.append(perf_counter()-start)
        return dict(model=model,requested_threads=threads,startup_seconds=startup,token_limit=length,
                    rolling_requested=rolling,completion=result,median_request_seconds=median(times),
                    request_seconds=times, median_tokens_per_second=None if worker.chat else length/median(times),
                    before=before,after=sensors(worker.proc.pid))
    finally:
        worker.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    parser.add_argument('prompt')
    parser.add_argument('--length', type=int, default=64)
    parser.add_argument('--threads', nargs='+', type=int, default=[1])
    parser.add_argument('--compare-rolling', action='store_true', help='Compare strict and rolling RoPE windows')
    args = parser.parse_args()
    if min(args.length,*args.threads)<1:
        parser.error('length and thread counts must be positive')
    runs = [benchmark(args.model,args.prompt,args.length,t,r) for t in args.threads
            for r in ([False, True] if args.compare_rolling else [False])]
    print(json.dumps(dict(device=report(),runs=runs),indent=2))
