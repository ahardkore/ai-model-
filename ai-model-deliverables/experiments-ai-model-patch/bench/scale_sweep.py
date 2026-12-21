"""Run the scale grid (2 recipes x 3 seeds) two jobs at a time and summarise it.

Usage:
    python bench/scale_sweep.py                 # width 128 / 3 layers, 40k steps
    python bench/scale_sweep.py --width 256 --seeds 1 --tag wide
Raw records land in bench/scale/<tag>-<recipe>-s<seed>.json; summary in bench/scale/<tag>-summary.json.
"""
import argparse, json, os, statistics, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'scale'
LOGS = HERE.parent / 'data' / 'logs'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--tag', default='w128')
    p.add_argument('--width', type=int, default=128)
    p.add_argument('--layers', type=int, default=3)
    p.add_argument('--heads', type=int, default=8)
    p.add_argument('--steps', type=int, default=40000)
    p.add_argument('--seeds', default='1,2,3')
    p.add_argument('--recipes', default='plain,lean')
    p.add_argument('--parallel', type=int, default=2)
    p.add_argument('--lr', type=float, help='Override the recipe learning rate for every job in this sweep')
    a = p.parse_args()
    jobs = []
    for seed in [int(s) for s in a.seeds.split(',')]:
        for recipe in a.recipes.split(','):
            name = f'{a.tag}-{recipe}-s{seed}'
            cmd = [sys.executable, '-u', str(HERE/'scale_run.py'), '--recipe', recipe, '--seed', str(seed),
                   '--width', str(a.width), '--layers', str(a.layers), '--heads', str(a.heads),
                   '--steps', str(a.steps), '--out', str(OUT/f'{name}.json'),
                   '--weights', str(HERE.parent/'data'/'weights'/f'{name}.npz')]
            if a.lr:
                cmd += ['--lr', str(a.lr)]
            jobs.append((name, cmd))
    LOGS.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OPENBLAS_NUM_THREADS='1')
    running = []
    while jobs or running:
        while jobs and len(running) < a.parallel:
            name, cmd = jobs.pop(0)
            log = open(LOGS/f'{name}.log', 'w')
            print(time.strftime('%H:%M:%S'), 'start', name, flush=True)
            running.append((name, subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=HERE.parents[2]), log))
        time.sleep(5)
        for entry in list(running):
            name, proc, log = entry
            if proc.poll() is not None:
                log.close()
                running.remove(entry)
                print(time.strftime('%H:%M:%S'), 'done', name, 'rc', proc.returncode, flush=True)
    summary = {}
    for recipe in a.recipes.split(','):
        records = [json.loads((OUT/f'{a.tag}-{recipe}-s{s}.json').read_text()) for s in
                   [int(x) for x in a.seeds.split(',')]]
        values = [r['val_loss'] for r in records]
        summary[recipe] = dict(
            mean=round(statistics.mean(values), 5),
            sd=round(statistics.stdev(values), 5) if len(values) > 1 else None,
            seeds=[r['seed'] for r in records], values=values, lr=records[0]['lr'],
            tokens_seen=records[0]['tokens_seen'], steps=records[0]['steps'],
            train_seconds=round(statistics.mean(r['train_seconds'] for r in records), 1),
            parameters=records[0]['parameters'], width=a.width, layers=a.layers, heads=a.heads)
    (OUT/f'{a.tag}-summary.json').write_text(json.dumps(summary, indent=1) + '\n')
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
