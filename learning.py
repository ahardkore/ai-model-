"""Transfer an existing tokenizer and parameters to an expanded alphabet."""
import numpy as np
from language import encode, byte_mode


def expand(model, text, rng):
    w = model.copy()
    chars = w.pop('chars').tolist()
    heads = int(w.pop('heads', 1))
    pairs = np.asarray(w.pop('pairs', []), dtype=int).reshape(-1, 2)
    base = len(chars)-len(pairs)
    new = [] if byte_mode(chars) else sorted(set(text)-set(chars[:base]))
    if new:
        # BPE tokens follow the base alphabet. Shift their references and both
        # vocabulary axes together so old tokens keep their trained vectors.
        pairs = pairs + (pairs >= base)*len(new)
        chars[base:base] = new
        width = w['E'].shape[1]
        for key, std in [('E', .25), ('O', width**-.5)]:
            rows = w[key] if key == 'E' else w[key].T
            extra = rng.normal(0, std, (len(new),width)).astype('f')
            rows = np.concatenate((rows[:base], extra, rows[base:]))
            w[key] = rows if key == 'E' else rows.T.copy()
    data = np.array(encode(text,chars,pairs))
    if len(data)<2:
        raise ValueError('Fine-tuning requires at least two encoded tokens')
    return w, chars, pairs, data, heads
