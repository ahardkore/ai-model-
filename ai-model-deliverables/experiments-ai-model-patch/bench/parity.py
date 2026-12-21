"""Snapshot legacy training paths so the patch can be checked for bit-identical defaults."""
import sys
from pathlib import Path
sys.path.insert(0, '/tmp/bench')
from corpus import build
root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
import numpy as np
import tiny

train_text, _ = build('/tmp/aim-base')
text = train_text[:6000]
cases = {
    'plain': dict(width=32, context=32, heads=2, layers=2, merges=4, clip=1., warmup=10),
    'modern': dict(width=32, context=32, heads=2, layers=2, merges=4, modern=True, warmup=5),
    'rope_gqa': dict(width=32, context=32, heads=4, kv_heads=2, layers=2, rope=True, warmup=5),
}
for name, kwargs in cases.items():
    w = tiny.train(text, 40, learning_rate=.003, **kwargs)
    np.savez(Path(out)/f'{name}.npz', **w)
print('wrote', out)
