"""Measure GGUF decoding with and without speculation, on the same prompts.

Run on the target board (for example a Pi 5 with 4 GB):

    python gguf_speed_bench.py /path/model.gguf --draft /path/small.gguf

Each mode runs in its own process, so peak memory is not shared between modes.
Greedy decoding is used throughout. A speculative mode is lossless in theory,
so each mode's output is compared with the plain run; any difference is
reported, not hidden. Acceptance is measured from the emitted tokens (see
grove_speculation.score).

Prompts are short and mixed: some copy from the input (where prompt lookup
should help) and some do not. The report keeps them apart.
"""
import argparse
import hashlib
import json
import os
import resource
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAX_NEW = 64
PROMPTS = [
    ('copy', 'Fix the spelling only, and return the text unchanged otherwise.\n\n'
             'The quick brwon fox jumps over the lazy dog. The quick brwon fox jumps over the lazy dog again.'),
    ('copy', 'Rewrite this note with the same sentences, adding one word to the last sentence.\n\n'
             'Invoice 4411 is due on Friday. Please send the payment to the usual account. '
             'Invoice 4411 is due on Friday.'),
    ('free', 'In two sentences, explain why a small computer might run a language model slowly.'),
    ('free', 'List three good uses for a home assistant that works without the internet.'),
    ('free', 'Write a short greeting for someone starting a new job on Monday.'),
]


def _child(argv):
    """Run one mode in this process and print a JSON report on stdout."""
    import grove_speculation as gs
    from llama_cpp import Llama
    model, draft_path, mode, tokens, threads = argv
    draft = gs.build_draft(mode, None if draft_path == '-' else draft_path, int(tokens), 1024, int(threads))
    kwargs = dict(model_path=model, n_ctx=1024, verbose=False, n_threads=int(threads),
                  n_threads_batch=int(threads))
    if draft is not None:
        kwargs['draft_model'] = draft
    started = time.monotonic()
    engine = Llama(**kwargs)
    load_seconds = time.monotonic() - started
    spec = None
    if draft is not None:
        spec = gs.Speculation(engine, draft, mode, os.path.basename(model),
                              None if draft_path == '-' else os.path.basename(draft_path))
    results = []
    warm = engine.tokenize(PROMPTS[0][1].encode(), add_bos=True)
    for _ in engine.generate(warm, temp=0.0, reset=True):
        break  # warm the pages; not timed
    for kind, text in PROMPTS:
        toks = engine.tokenize(text.encode(), add_bos=True)
        if spec:
            spec.begin()
        emitted, first_at = [], None
        begun = time.monotonic()
        for token in engine.generate(toks, temp=0.0, reset=True):
            if first_at is None:
                first_at = time.monotonic()
            emitted.append(int(token))
            if len(emitted) >= MAX_NEW or token == engine.token_eos():
                break
        ended = time.monotonic()
        line = spec.finish() if spec else None
        decode_seconds = max(ended - (first_at or ended), 1e-9)
        results.append(dict(kind=kind, tokens=len(emitted),
                            prefill_seconds=round((first_at or ended) - begun, 3),
                            decode_tok_s=round((len(emitted) - 1) / decode_seconds, 2) if len(emitted) > 1 else 0.0,
                            output_sha=hashlib.sha256(json.dumps(emitted).encode()).hexdigest()[:16],
                            accepted=line['accepted'] if line else None,
                            compared=line['compared'] if line else None))
    peak_mib = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    print(json.dumps(dict(mode=mode, load_seconds=round(load_seconds, 2), peak_rss_mib=peak_mib,
                          results=results, totals=spec.totals if spec else None)))


def _run_mode(model, draft, mode, tokens, threads):
    command = [sys.executable, str(Path(__file__).resolve()), '--child', model, draft or '-', mode,
               str(tokens), str(threads)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=1800, cwd=str(ROOT))
    if done.returncode != 0:
        raise RuntimeError('%s run failed: %s' % (mode, done.stderr.strip()[-400:]))
    return json.loads(done.stdout.strip().splitlines()[-1])


def _summary(report, baseline):
    rows = report['results']
    copy = [r['decode_tok_s'] for r in rows if r['kind'] == 'copy']
    free = [r['decode_tok_s'] for r in rows if r['kind'] == 'free']
    same = None
    if baseline is not None:
        same = all(a['output_sha'] == b['output_sha'] for a, b in zip(rows, baseline['results']))
    totals = report.get('totals') or {}
    rate = None
    if totals.get('compared'):
        rate = round(totals['accepted'] / totals['compared'], 3)
    return dict(mode=report['mode'], load_seconds=report['load_seconds'], peak_rss_mib=report['peak_rss_mib'],
                copy_tok_s=round(statistics.median(copy), 2) if copy else None,
                free_tok_s=round(statistics.median(free), 2) if free else None,
                acceptance=rate, accepted=totals.get('accepted'), compared=totals.get('compared'),
                identical_to_plain=same)


def main(argv=None):
    if argv and argv[0] == '--child':
        _child(argv[1:])
        return 0
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('model')
    parser.add_argument('--draft', default=None, help='small .gguf for draft mode (optional)')
    parser.add_argument('--tokens', type=int, default=4, help='tokens proposed per step')
    parser.add_argument('--threads', type=int, default=os.cpu_count() or 4)
    parser.add_argument('--json', default=str(ROOT / 'grove-data' / 'speed-bench.json'))
    args = parser.parse_args(argv)
    modes = ['off', 'lookup'] + (['draft'] if args.draft else [])
    reports = {}
    for mode in modes:
        reports[mode] = _run_mode(args.model, args.draft if mode == 'draft' else None, mode, args.tokens, args.threads)
    plain = reports['off']
    table = [_summary(reports[mode], plain) for mode in modes]
    output = dict(model=os.path.basename(args.model), draft=os.path.basename(args.draft) if args.draft else None,
                  tokens=args.tokens, max_new=MAX_NEW, summary=table, runs=reports,
                  at=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()))
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(output, indent=1), encoding='utf8')
    header = ('mode', 'load_s', 'peak_MiB', 'copy_tok/s', 'free_tok/s', 'accept', 'identical')
    print(' | '.join(header))
    for row in table:
        print(' | '.join(str(v) for v in (row['mode'], row['load_seconds'], row['peak_rss_mib'],
                                          row['copy_tok_s'], row['free_tok_s'], row['acceptance'],
                                          row['identical_to_plain'])))
    print('written', args.json)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
