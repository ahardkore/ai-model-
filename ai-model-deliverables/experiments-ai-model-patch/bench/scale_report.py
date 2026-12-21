"""Aggregate scale-run records into bench/scale/<tag>-summary.json and print a Markdown table.

Usage: python bench/scale_report.py w128 [w256 ...]
"""
import json, statistics, sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'scale'


def spread(values):
    return (round(statistics.mean(values), 4), round(statistics.stdev(values), 4) if len(values) > 1 else None)


def main():
    for tag in sys.argv[1:]:
        records = []
        for recipe in ('plain', 'lean'):
            for seed in range(1, 10):
                path = OUT/f'{tag}-{recipe}-s{seed}.json'
                if path.exists():
                    records.append(json.loads(path.read_text(encoding='utf8')))
        summary = dict(tag=tag, recipes={})
        print(f'\n### {tag}\n')
        print('| Recipe | LR | Seeds | Held-out loss, all windows (mean ± sd) | Novel windows only (mean ± sd) | Steps × ctx tokens | Train s | Params |')
        print('| --- | --- | --- | --- | --- | --- | --- | --- |')
        for recipe in ('plain', 'lean'):
            rs = [r for r in records if r['recipe'] == recipe]
            if not rs:
                continue
            full = [r['val_loss'] for r in rs]
            novel = [r['val_loss_novel'] for r in rs]
            m_full, s_full = spread(full)
            m_nov, s_nov = spread(novel)
            summary['recipes'][recipe] = dict(
                lr=rs[0]['lr'], seeds=[r['seed'] for r in rs], val_loss=full, val_loss_novel=novel,
                mean=m_full, sd=s_full, mean_novel=m_nov, sd_novel=s_nov,
                overlap_windows=[r['overlap_windows'] for r in rs],
                steps=rs[0]['steps'], context=rs[0]['context'], tokens_seen=rs[0]['tokens_seen'],
                width=rs[0]['width'], layers=rs[0]['layers'], heads=rs[0]['heads'], parameters=rs[0]['parameters'],
                train_seconds=round(statistics.mean(r['train_seconds'] for r in rs), 1))
            d = summary['recipes'][recipe]
            print(f"| {recipe} | {d['lr']} | {','.join(map(str, d['seeds']))} | {m_full:.4f} ± {s_full if s_full is not None else 'n/a'} | "
                  f"{m_nov:.4f} ± {s_nov if s_nov is not None else 'n/a'} | {d['steps']} × {d['context']} = {d['tokens_seen']:,} | "
                  f"{d['train_seconds']} | {d['parameters']:,} |")
        if {'plain', 'lean'} <= summary['recipes'].keys():
            p, l = summary['recipes']['plain'], summary['recipes']['lean']
            summary['lean_vs_plain_full_pct'] = round(100*(l['mean']-p['mean'])/p['mean'], 2)
            summary['lean_vs_plain_novel_pct'] = round(100*(l['mean_novel']-p['mean_novel'])/p['mean_novel'], 2)
            print(f"\nLean vs plain: {summary['lean_vs_plain_full_pct']}% (all windows), "
                  f"{summary['lean_vs_plain_novel_pct']}% (novel windows).")
        (OUT/f'{tag}-summary.json').write_text(json.dumps(summary, indent=1) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
