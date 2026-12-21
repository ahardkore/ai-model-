"""Train one configuration on the larger corpus and write a raw JSON record.

Recipes (learning rate from the earlier small-corpus study, not re-tuned here):
  plain : rope, clip 1, warmup 50, Adam at --lr (default .003)
  lean  : plain + --qk-norm --relu2 --warmdown .8 --weight-decay .1 (default .006)

Scoring after training, on the whole held-out shard set (validation never selects anything):
  * val_loss        mean next-character cross-entropy over every held-out token
  * val_loss_novel  the same over windows that share no 32-character piece with training
  * overlap_windows fraction of windows that do share such a piece (boilerplate, copied code)
Windows are non-overlapping, context+1 characters, the same scheme as tiny.evaluate.
Periodic validation during training (every 500 steps) uses a fixed sample of 10 evenly
spaced 2k-character chunks of the held-out text, and is logged only.
"""
import argparse, json, platform, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
import shards
import tiny

RECIPES = {
    'plain': dict(kw={}, lr=.003),
    'lean': dict(kw=dict(qk_norm=True, relu2=True, warmdown=.8, weight_decay=.1), lr=.006),
}
PIECE = 32
STRIDE = 16


def windows_text(text, context):
    for i in range(0, len(text)-1, context):
        yield i, text[i:i+context+1]


def overlaps_training(window, train_text):
    pieces = range(0, max(1, len(window)-PIECE+1), STRIDE)
    return any(window[k:k+PIECE] in train_text for k in pieces)


def score(model, held, held_text, train_text, heads, context):
    total, count = 0., 0
    novel_total, novel_count, overlap_windows, windows = 0., 0, 0, 0
    for i in range(0, len(held)-1, context):
        window = held[i:i+context+1]
        logits = tiny.forward(model, window[:-1], heads=heads)
        losses = np.logaddexp.reduce(logits, axis=1) - logits[np.arange(len(window)-1), window[1:]]
        total += losses.sum()
        count += len(losses)
        windows += 1
        if overlaps_training(held_text[i:i+context+1], train_text):
            overlap_windows += 1
        else:
            novel_total += losses.sum()
            novel_count += len(losses)
    return dict(val_loss=round(float(total/count), 5),
                val_loss_novel=round(float(novel_total/novel_count), 5) if novel_count else None,
                novel_tokens=int(novel_count), overlap_windows=round(overlap_windows/windows, 4), windows=windows)


def periodic_sample(text, chunks=10, size=2000):
    starts = np.linspace(0, max(0, len(text)-size), chunks).astype(int)
    return ''.join(text[s:s+size] for s in starts)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--recipe', choices=RECIPES, required=True)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--width', type=int, default=128)
    p.add_argument('--layers', type=int, default=3)
    p.add_argument('--heads', type=int, default=8)
    p.add_argument('--context', type=int, default=64)
    p.add_argument('--steps', type=int, default=40000)
    p.add_argument('--lr', type=float)
    p.add_argument('--data', type=Path, default=HERE.parent / 'data' / 'large-corpus')
    p.add_argument('--weights', type=Path, help='Also save the trained NPZ here (kept out of Git)')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    recipe = RECIPES[a.recipe]
    lr = a.lr or recipe['lr']
    train_text, train_shards = shards.load([a.data / 'train'])
    val_text, val_shards = shards.load([a.data / 'val'])
    chars, number = shards.counts(train_text)
    known = set(chars)
    held_text = ''.join(c for c in val_text if c in known)
    dropped = len(val_text) - len(held_text)
    held = shards.tokens(held_text, chars)[0]
    t0 = time.perf_counter()
    model = tiny.train(train_text, a.steps, width=a.width, context=a.context, heads=a.heads, layers=a.layers,
                       clip=1., warmup=50, rope=True, learning_rate=lr, seed=a.seed,
                       validation=periodic_sample(held_text), **recipe['kw'])
    train_seconds = time.perf_counter() - t0
    t1 = time.perf_counter()
    metrics = score(model, held, held_text, train_text, a.heads, a.context)
    eval_seconds = time.perf_counter() - t1
    if a.weights:
        a.weights.parent.mkdir(parents=True, exist_ok=True)
        np.savez(a.weights, **model)
    record = dict(recipe=a.recipe, seed=a.seed, lr=lr, kw=recipe['kw'], width=a.width, layers=a.layers, heads=a.heads,
                  context=a.context, steps=a.steps, warmup=50, clip=1., rope=True,
                  tokens_seen=a.steps*a.context, train_characters=len(train_text), train_shards=len(train_shards),
                  validation_shards=len(val_shards), vocabulary=len(chars), validation_tokens=int(len(held)),
                  validation_dropped=int(dropped), **metrics,
                  parameters=int(sum(v.size for k, v in model.items() if v.dtype.kind == 'f')),
                  train_seconds=round(train_seconds, 2), eval_seconds=round(eval_seconds, 2),
                  python=platform.python_version(), numpy=np.__version__)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(record, indent=1) + '\n', encoding='utf8')
    print(json.dumps(record))


if __name__ == '__main__':
    main()
