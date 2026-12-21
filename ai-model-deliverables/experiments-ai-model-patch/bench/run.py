"""Train one tiny.py configuration and report held-out loss."""
import argparse, json, time, sys
from pathlib import Path
sys.path.insert(0, '/tmp/bench')
from corpus import build

p = argparse.ArgumentParser()
p.add_argument('--root', default='/tmp/aim')
p.add_argument('--steps', type=int, default=600)
p.add_argument('--width', type=int, default=64)
p.add_argument('--context', type=int, default=64)
p.add_argument('--heads', type=int, default=4)
p.add_argument('--layers', type=int, default=2)
p.add_argument('--crop', type=int, default=0)
p.add_argument('--crop-size', type=int, default=20000)
p.add_argument('--val-size', type=int, default=12000)
p.add_argument('--lr', type=float, default=.003)
p.add_argument('--warmup', type=int, default=50)
p.add_argument('--json')
p.add_argument('--kw', default='{}')  # extra train kwargs as JSON
p.add_argument('--chat', action='store_true')
a = p.parse_args()
sys.path.insert(0, a.root)
import numpy as np
import tiny
from language import encode

kwargs = json.loads(a.kw)
if a.chat:
    import random, json as js
    from foundation import examples
    rows = examples()
    random.Random(a.crop).shuffle(rows)
    cut = int(len(rows)*.8)
    train_text = '\n'.join(js.dumps(r) for r in rows[:cut])
    val_rows = rows[cut:]
else:
    train_text, val_text = build('/tmp/aim-base')
    start = (a.crop*3719) % max(1, len(train_text)-a.crop_size-1)
    train_text = train_text[start:start+a.crop_size]
    vocab = set(train_text)
    val_text = ''.join(c for c in val_text if c in vocab)[:a.val_size]

t0 = time.perf_counter()
w = tiny.train(train_text, a.steps, width=a.width, context=a.context, heads=a.heads,
               layers=a.layers, clip=1., warmup=a.warmup, rope=True, chat=a.chat,
               learning_rate=a.lr, **kwargs)
train_seconds = time.perf_counter()-t0
t1 = time.perf_counter()
if a.chat:
    import json as js
    from dialogue import format_records, response_mask
    ids = encode(format_records('\n'.join(js.dumps(r) for r in val_rows)), w['chars'].tolist(), w['pairs'])
    loss = tiny.evaluate(w, ids, a.heads, response_mask(ids))
else:
    ids = encode(val_text, w['chars'].tolist(), w['pairs'])
    loss = tiny.evaluate(w, ids, a.heads)
eval_seconds = time.perf_counter()-t1
record = dict(config=a.kw, lr=a.lr, warmup=a.warmup, crop=a.crop, steps=a.steps,
              width=a.width, context=a.context, heads=a.heads, layers=a.layers,
              val_loss=round(float(loss), 5), train_seconds=round(train_seconds, 2),
              eval_seconds=round(eval_seconds, 2), tokens=len(ids))
print(json.dumps(record))
if a.json:
    Path(a.json).write_text(json.dumps(record))
