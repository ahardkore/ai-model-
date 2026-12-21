"""Small character-level causal transformer, trained with NumPy."""
import argparse
import sys
from dialogue import byte_mode, chat_mode, format_records, response_mask, decode, prompt as chat_prompt, ASSISTANT
import hashlib
import json
import tempfile
from pathlib import Path
import numpy as np
import optimizer
import shards
from language import fit, encode, sample


def initialize(chars, width, context, rng, scaled=False):
    v = len(chars)
    if scaled:
        # nanochat init_weights: wide embedding, tiny output head, uniform projections,
        # zeroed residual writes and a 0.4x first MLP layer.
        s = 3**.5*width**-.5
        w = dict(E=rng.normal(0, .8, (v,width)), P=rng.normal(0, .25, (context,width)),
                 O=rng.normal(0, .001, (width,v)), G=np.zeros((width*2,width)),
                 F=rng.uniform(-.4*s, .4*s, (width,width*2)))
        for key in 'QKV':
            w[key] = rng.uniform(-s, s, (width,width))
        return {k: value.astype('f') for k, value in w.items()}
    shapes = dict(E=(v,width), P=(context,width), Q=(width,width), K=(width,width),
                  V=(width,width), F=(width,width*2), G=(width*2,width), O=(width,v))
    return {k: rng.normal(0, .25 if k in ('E','P') else a**-.5, (a,b)).astype('f')
            for k,(a,b) in shapes.items()}


def softmax(x):
    e = np.exp(x - x.max(axis=-1, keepdims=True))
    return e / e.sum(axis=-1, keepdims=True)


def normalize(t, scale=1.):
    """RMS-normalize the last axis and optionally sharpen it, with its own backward."""
    inv = ((t*t).mean(axis=-1, keepdims=True)+1e-5)**-.5
    x = t*inv
    def backward(dy):
        dy = dy*scale
        return inv*(dy - x*(dy*x).mean(axis=-1, keepdims=True))
    return x*scale, backward


def lr_multiplier(step, total, warmup, warmdown, final=.0):
    """Linear warmup, then a linear warmdown to final times the peak rate."""
    if warmup and step <= warmup:
        return step/warmup
    left = round(warmdown*total)
    if left and step > total-left:
        progress = (total-step)/left
        return progress + (1-progress)*final
    return 1.


def decay_multiplier(step, total):
    """Cosine decay from full strength to zero over the run."""
    return .5*(1+np.cos(np.pi*(step-1)/max(1, total)))


def hidden(h, w, suffix='', squared=False):
    gate = h @ w['F'+suffix]
    if 'U'+suffix not in w:
        if squared:
            return np.maximum(gate, 0)**2, gate
        return np.tanh(gate), None
    up = h @ w['U'+suffix]
    sigmoid = .5 + .5*np.tanh(.5*gate)
    return up*gate*sigmoid, (up, gate, sigmoid)


def rotate(x, start=0, inverse=False):
    """Rotate adjacent channels of [time, heads, channels]."""
    dim = x.shape[-1]
    angles = np.arange(start, start+len(x))[:,None,None] * 10000.**(-np.arange(0,dim,2)/dim)
    c = np.cos(angles).astype(x.dtype)
    s = np.sin(-angles if inverse else angles).astype(x.dtype)
    out = np.empty_like(x)
    a, b = x[...,::2], x[...,1::2]
    out[...,::2], out[...,1::2] = a*c-b*s, a*s+b*c
    return out


def block(w, x, heads, norm, rope=False, qk=False, squared=False):
    n = len(x)
    rms = 'U' in w
    if norm or rms:
        centered = x if rms else x - x.mean(axis=-1, keepdims=True)
        inv = ((centered**2).mean(axis=-1, keepdims=True)+1e-5)**-.5
        x = centered * inv
    def split(t):
        return t.reshape(n, heads, -1).swapaxes(0, 1)

    def merge(t):
        return t.swapaxes(0, 1).reshape(n, -1)

    dim = x.shape[-1] // heads
    q, k, v = ((x @ w[key]).reshape(n,-1,dim) for key in 'QKV')
    groups = heads // k.shape[1]
    if rope:
        q, k = rotate(q), rotate(k)
    if qk:
        # nanochat normalizes queries and keys per head and then sharpens both by 1.2.
        q, undo_q = normalize(q, 1.2)
        k, undo_k = normalize(k, 1.2)
    q = q.swapaxes(0,1)
    k, v = (np.repeat(t, groups, axis=1).swapaxes(0,1) for t in (k,v))

    def reduce_heads(t):
        return t.reshape(-1,groups,n,dim).sum(axis=1).swapaxes(0,1)
    scale = q.shape[-1] ** -.5
    scores = (q @ k.swapaxes(1, 2)) * scale
    rows, cols = np.triu_indices(n, 1)
    scores[:, rows, cols] = -np.inf
    a = softmax(scores)
    h = x + merge(a @ v)
    squared = squared and 'U' not in w
    f, gated = hidden(h, w, squared=squared)
    z = h + f @ w['G']
    def backward(dz):
        df = dz @ w['G'].T
        dh = dz
        extra = {}
        if squared:
            df = df*(2*np.maximum(gated, 0))
        elif gated is None:
            df = df*(1-f*f)
        else:
            up, gate, sigmoid = gated
            du = df * gate * sigmoid
            extra['U'] = h.T @ du
            dh = dh + du @ w['U'].T
            df = df * up * sigmoid * (1 + gate*(1-sigmoid))
        dh = dh + df @ w['F'].T
        da = split(dh) @ v.swapaxes(1, 2)
        ds = scale * a * (da - (a * da).sum(axis=-1, keepdims=True))
        dq = (ds @ k).swapaxes(0,1)
        dk = reduce_heads(ds.swapaxes(1,2) @ q)
        dv = reduce_heads(a.swapaxes(1,2) @ split(dh))
        if qk:
            dq, dk = undo_q(dq), undo_k(dk)
        if rope:
            dq, dk = rotate(dq, inverse=True), rotate(dk, inverse=True)
        dq, dk, dv = (t.reshape(n,-1) for t in (dq,dk,dv))
        dx = dh + dq @ w['Q'].T + dk @ w['K'].T + dv @ w['V'].T
        if rms:
            dx = inv*(dx-x*(dx*x).mean(-1, keepdims=True))
        elif norm:
            dx = inv*(dx-dx.mean(-1, keepdims=True)-x*(dx*x).mean(-1, keepdims=True))
        return dx, dict(**extra, G=f.T @ dz, F=h.T @ df, Q=x.T @ dq, K=x.T @ dk, V=x.T @ dv)
    return z, backward


def forward(w, ids, targets=None, heads=1, mask=None):
    n = len(ids)
    rope = not w['P'].size
    qk, squared, embed = 'qk_norm' in w, 'squared' in w, 'embed_norm' in w
    z = w['E'][ids] if rope else w['E'][ids] + w['P'][:n]
    undo_embed = None
    if embed:
        z, undo_embed = normalize(z)
    stack = []
    suffix = ''
    while 'Q'+suffix in w:
        layer = {key:w[key+suffix] for key in 'QKVFGU' if key+suffix in w}
        z, backward = block(layer, z, heads, 'Q1' in w, rope, qk, squared)
        stack.append((suffix, backward))
        suffix = str(len(stack))
    logits = z @ w['O']
    if targets is None:
        return logits
    p = softmax(logits)
    ix = (np.arange(n), targets)
    weights = np.ones(n) if mask is None else np.array(mask,dtype=float,copy=True)
    if not weights.sum():
        raise ValueError('No response targets in window')
    weights /= weights.sum()
    # Cross-entropy in log space remains consistent with the gradient even
    # when a very unlikely target underflows to zero in softmax.
    shifted = logits - logits.max(axis=1, keepdims=True)
    loss = np.dot(np.log(np.exp(shifted).sum(axis=1)) - shifted[ix],weights)
    p[ix] -= 1
    p *= weights[:,None]
    dx = p @ w['O'].T
    grad = dict(O=z.T @ p, E=np.zeros_like(w['E']), P=np.zeros_like(w['P']))
    for suffix, backward in reversed(stack):
        dx, partial = backward(dx)
        grad.update({key+suffix:value for key,value in partial.items()})
    if embed:
        dx = undo_embed(dx)
    np.add.at(grad['E'], ids, dx)
    if not rope:
        grad['P'][:n] = dx
    return loss, grad


def evaluate(w, ids, heads, mask=None):
    total = 0.
    context = len(w['P'])
    for i in range(0, len(ids)-1, context):
        window = ids[i:i+context+1]
        logits = forward(w, window[:-1], heads=heads)
        losses = np.logaddexp.reduce(logits, axis=1)-logits[np.arange(len(window)-1),window[1:]]
        total += losses.sum() if mask is None else losses[mask[i+1:i+len(window)]].sum()
    return total/(len(ids)-1 if mask is None else mask[1:].sum())


def saved_vocabulary(path):
    """(chars, pairs) stored by an earlier run, or None for legacy checkpoints."""
    with np.load(path, allow_pickle=False) as saved:
        if 'chars' not in saved.files:
            return None
        return saved['chars'].tolist(), saved['pairs'].tolist()


def train(text, steps, width=32, context=32, heads=1, checkpoint=None, resume=False, layers=1, merges=0, modern=False, clip=0., warmup=0, rope=False, kv_heads=None, validation=None, base=None, best=None, learning_rate=.003, byte=False, chat=False, aligned=False,
          scaled_init=False, qk_norm=False, relu2=False, embed_norm=False, muon=False, weight_decay=0., warmdown=0., final_lr_frac=0., horizon=None,
          batch=1, seed=42, eval_tokens=0):
    if heads < 1 or width % heads:
        raise ValueError("heads must be a positive divisor of width")
    if min(steps, width, context, len(text)-1) < 1:
        raise ValueError('Need positive settings and at least two characters')
    rng = np.random.default_rng(seed)
    if layers < 1 or merges < 0:
        raise ValueError('Need positive layers and nonnegative merges')
    if clip < 0 or warmup < 0 or not np.isfinite(learning_rate) or learning_rate <= 0:
        raise ValueError('Need positive learning rate and nonnegative clip and warmup')
    if weight_decay < 0 or not 0 <= warmdown < 1 or not 0 <= final_lr_frac <= 1:
        raise ValueError('Need nonnegative weight decay, warmdown fraction below 1 and final fraction in [0, 1]')
    if batch < 1 or eval_tokens < 0:
        raise ValueError('Need at least one window per step and a nonnegative evaluation size')
    if best and (validation is None or best.exists() or best == checkpoint):
        raise ValueError('Best export needs validation and a fresh separate destination')
    best_loss = float('inf')
    original = load_model(base) if base else None
    if base:
        if (chat and not chat_mode(original['chars'])) or (byte and not byte_mode(original['chars'])):
            raise ValueError('Tokenizer must match base model')
        byte,chat = byte_mode(original['chars']),chat_mode(original['chars'])
    if chat:
        text = format_records(text)
        if validation is not None:
            validation = format_records(validation)
    if base:
        from learning import expand
        w, chars, pairs, data, heads = expand(original,text,rng)
        n = min(len(w['P']), len(data)-1)
        width, context = w['E'].shape[1], len(w['P'])
    else:
        # A checkpoint's vocabulary is authoritative: a grown corpus is encoded with it
        # and any character it does not contain is rejected, never remapped.
        resumed = saved_vocabulary(checkpoint) if resume else None
        if resumed is not None:
            chars, pairs = resumed
            if pairs or byte or chat:
                data = np.asarray(encode(text, chars, pairs), dtype=shards.token_dtype(len(chars)))
            else:
                data = shards.tokens(text, chars)[0]
        elif merges or byte or chat:
            chars, pairs, data = fit(text, merges, byte, chat)
            data = np.asarray(data, dtype=shards.token_dtype(len(chars)))
        else:
            chars, _ = shards.counts(text)
            pairs = []
            data = shards.tokens(text, chars)[0]
        n = min(context, len(data)-1)
        w = initialize(chars, width, n, rng, scaled_init)
        for i in range(1, layers):
            extra = initialize(chars, width, n, rng, scaled_init)
            w.update({key+str(i):extra[key] for key in 'QKVFG'})
        if kv_heads is None:
            kv_heads = heads
        if kv_heads < 1 or heads % kv_heads:
            raise ValueError('KV heads must divide query heads')
        if rope:
            if (width // heads) % 2:
                raise ValueError('RoPE requires an even head dimension')
            # A zero-column position table stores the context length without learned offsets.
            w['P'] = np.empty((n,0), dtype='f')
        if kv_heads != heads:
            for key in w:
                if key.startswith(('K','V')):
                    w[key] = w[key][:,:width//heads*kv_heads].copy()
        if modern:
            for i in range(layers):
                w['U'+str(i or '')] = rng.normal(0, width**-.5, (width, 2*width)).astype('f')
    # Architecture markers ride along in the archive so inference rebuilds the same graph.
    for name, enabled in (('embed_norm', embed_norm), ('qk_norm', qk_norm), ('squared', relu2)):
        if enabled:
            w[name] = np.array(1)
    if validation is not None:
        if byte or chat or pairs:
            heldout = np.asarray(encode(validation, chars, pairs))
        else:
            # Held-out text may contain characters the training shards never used.
            heldout, dropped = shards.tokens(validation, chars, drop_unknown=True)
            if dropped:
                print(f'validation: dropped {dropped} characters outside the training vocabulary')
        if len(heldout)<2:
            raise ValueError('Need at least two validation tokens')
    mask = response_mask(data) if chat else None
    if chat:
        prefix = np.cumsum(mask,dtype=np.int64)
        starts = np.flatnonzero(prefix[n:] > prefix[:-n])
    if aligned:
        if not chat:
            raise ValueError('Aligned samples require chat data')
        # Train on complete exchanges, without leaking adjacent examples.
        offsets=np.flatnonzero(data==256)
        ends=np.r_[offsets[1:],len(data)]-1
        if not len(offsets) or np.any(ends-offsets>n):
            raise ValueError('Exchange exceeds aligned context')
    def snapshot():
        return dict(pairs=np.array(pairs,dtype=int).reshape(-1,2), chars=np.array(chars), heads=np.array(heads), **w)
    m = {key: np.zeros_like(value) for key,value in w.items()}
    r = {key: np.zeros_like(value) for key,value in w.items()}
    v = {key: optimizer.second_moment(value) for key,value in w.items()
         if muon and key[0] in 'QKVFGU'}
    start = 0
    # The signature no longer hashes the corpus text, so a corpus that grows between
    # runs resumes into the same table; the vocabulary check above guards the alphabet.
    # Checkpoints written before this change carry the text hash and still match
    # while the text is unchanged (legacy).
    legacy_head = json.dumps([hashlib.sha256(text.encode()).hexdigest(), width, context, heads])
    extra = ''
    if base:
        extra += json.dumps(['base', hashlib.sha256(text.encode()).hexdigest()])
    if byte or chat:
        extra += 'chat1' if chat else 'byte1'
    if aligned:
        extra+='aligned'
    if layers != 1 or merges:
        extra += json.dumps([layers, merges])
    if modern or clip or warmup:
        extra += json.dumps([modern, float(clip), warmup])
    if rope or kv_heads != heads:
        extra += json.dumps([rope, kv_heads])
    if base:
        with Path(base).open('rb') as source:
            extra += hashlib.file_digest(source, 'sha256').hexdigest()
    if learning_rate != .003:
        extra += json.dumps(learning_rate)
    if scaled_init or qk_norm or relu2 or embed_norm or muon or weight_decay or warmdown or final_lr_frac:
        extra += json.dumps([scaled_init, qk_norm, relu2, embed_norm, muon,
                             float(weight_decay), float(warmdown), float(final_lr_frac)])
    if batch != 1:
        extra += json.dumps(['batch', batch])
    if seed != 42:
        extra += json.dumps(['seed', seed])
    signature = json.dumps([width, context, heads]) + extra
    legacy = legacy_head + extra
    groups = {'w': w, 'm': m, 'r': r}
    if muon:
        groups['v'] = v
    if resume:
        with np.load(checkpoint, allow_pickle=False) as saved:
            if str(saved['signature']) not in (signature, legacy):
                raise ValueError('Corpus or model settings differ from checkpoint')
            start = int(saved['step'])
            rng.bit_generator.state = json.loads(str(saved['rng']))
            for prefix, group in groups.items():
                for key in group:
                    group[key] = saved[prefix + key]
    elif checkpoint and checkpoint.exists():
        raise FileExistsError('Use --resume or choose a new checkpoint')
    if resume:
        # Schedules end at the run horizon, so a resume inherits it instead of restretching it.
        with np.load(checkpoint, allow_pickle=False) as saved:
            if 'horizon' in saved.files and horizon is None:
                horizon = int(saved['horizon'])
    horizon = max(horizon or steps, start+steps)
    def window():
        if aligned:
            idx=rng.integers(len(offsets))
            i,end=offsets[idx],ends[idx]
        else:
            i = rng.choice(starts) if chat else rng.integers(len(data)-n)
            end=i+n
        return forward(w, data[i:end], data[i+1:end+1], heads, mask[i+1:end+1] if chat else None)
    for t in range(start+1, start+steps+1):
        loss, grad = window()
        for _ in range(batch-1):
            # Batch rows are independent random windows; the gradient is their mean.
            extra_loss, extra_grad = window()
            loss += extra_loss
            for key in grad:
                grad[key] = grad[key] + extra_grad[key]
        if batch > 1:
            loss /= batch
            for key in grad:
                grad[key] = grad[key] / batch
        if clip:
            magnitude = np.sqrt(sum(np.sum(g*g) for g in grad.values()))
            if magnitude > clip:
                for g in grad.values():
                    g *= clip/magnitude
        rate = learning_rate * lr_multiplier(t, horizon, warmup, warmdown, final_lr_frac)
        decay = weight_decay * decay_multiplier(t, horizon)
        if muon:
            # nanochat keeps 2D matrices in Muon and everything else in AdamW.
            matrices = [key for key in grad if key[0] in 'QKVFGU']
            optimizer.muon(w, grad, m, v, matrices, rate, weight_decay=decay)
            optimizer.adamw(w, grad, m, r, [key for key in grad if key not in matrices],
                            rate, t, weight_decay=decay)
        else:
            optimizer.adamw(w, grad, m, r, list(grad), rate, t, weight_decay=decay)
        if checkpoint and (t % 500 == 0 or t == start + steps):
            arrays = {prefix+k:v for prefix,g in groups.items() for k,v in g.items()}
            with tempfile.TemporaryDirectory(dir=checkpoint.parent) as folder:
                tmp = Path(folder) / 'state.npz'
                np.savez(tmp, signature=signature, step=t, horizon=horizon,
                         chars=np.array(chars), pairs=np.array(pairs,dtype=int).reshape(-1,2),
                         rng=json.dumps(rng.bit_generator.state), **arrays)
                tmp.replace(checkpoint)
        if t in (1, start+steps) or t % 500 == 0:
            metrics = f'step {t}: training loss {loss:.4f}'
            if validation is not None:
                scored = heldout[:eval_tokens] if eval_tokens else heldout
                score = evaluate(w, scored, heads, response_mask(scored) if chat else None)
                metrics += f' validation loss {score:.4f}'
                if best and score < best_loss:
                    best_loss = score
                    with tempfile.TemporaryDirectory(dir=best.parent) as folder:
                        tmp = Path(folder)/'best.npz'
                        np.savez(tmp, **snapshot())
                        tmp.replace(best)
                    metrics += ' (best)'
            print(metrics)
    return snapshot()


def quantize(model):
    packed = dict(model)
    for key, value in model.items():
        if value.dtype.kind == 'f' and value.size:
            scale = np.float32(np.max(np.abs(value)) / 127 or 1)
            packed[key] = np.rint(value / scale).clip(-127, 127).astype(np.int8)
            packed[key + '_scale'] = scale
    return packed


def load_model(path, native=False):
    with np.load(path, allow_pickle=False) as archive:
        w = dict(archive)
    for key in list(w):
        if key.endswith('_scale'):
            name = key[:-6]
            scale = w.pop(key)
            if native and name not in ('E','P'):
                from native import Matrix
                w[name] = Matrix(w[name], scale)
            else:
                w[name] = w[name].astype('f') * scale
    if native and isinstance(w['O'], np.ndarray):
        raise ValueError('Native mode needs an --int8 export')
    return w


class Engine:
    """Keep weights resident and reuse projected keys/values at fixed positions."""
    def __init__(self, path, native=False):
        self.w = load_model(path, native)
        self.heads = int(self.w.pop('heads', 1))
        self.chars = self.w.pop('chars').tolist()
        self.byte, self.chat = byte_mode(self.chars), chat_mode(self.chars)
        self.pairs = self.w.pop('pairs', [])
        self.native = native
        self.context = len(self.w['P'])
        self.rng = np.random.default_rng()

    def logits(self, ids, cache):
        # Sliding the window changes absolute position embeddings for every token.
        # Invalidate rather than silently changing the trained model's behavior.
        w = self.w
        n = len(ids)
        start = len(cache.get('ids', ()))
        if not start or start >= n or ids[:start] != cache['ids']:
            start = 0
        rope = not w['P'].size
        x = w['E'][ids[start:]]
        if not rope:
            x = x + w['P'][start:n]
        if 'embed_norm' in w:
            x = x*((x*x).mean(-1, keepdims=True)+1e-5)**-.5
        dim = x.shape[1] // self.heads
        suffix = ''
        depth = 0
        while 'Q'+suffix in w:
            if 'Q1' in w or 'U' in w:
                centered = x if 'U' in w else x - x.mean(axis=-1, keepdims=True)
                x = centered * ((centered**2).mean(axis=-1, keepdims=True)+1e-5)**-.5
            for key in ('K'+suffix, 'V'+suffix):
                if key not in cache:
                    cols = w[key].shape[1]
                    cache[key] = np.empty((self.context, cols//dim, dim), dtype='f')
                values = (x @ w[key]).reshape(len(x),-1,dim)
                if rope and key.startswith('K'):
                    values = rotate(values, start)
                if 'qk_norm' in w and key.startswith('K'):
                    values = values*((values*values).mean(-1, keepdims=True)+1e-5)**-.5*1.2
                cache[key][start:n] = values
            k, v = (cache[key+suffix][:n] for key in ('K','V'))
            depth += 1
            # Intermediate layers need every newly appended position. The last
            # layer needs only the query that predicts the next token.
            if 'Q'+str(depth) not in w:
                x = x[-1:]
            q = (x @ w['Q'+suffix]).reshape(len(x), self.heads, -1)
            if rope:
                q = rotate(q, n-len(q))
            if 'qk_norm' in w:
                q = q*((q*q).mean(-1, keepdims=True)+1e-5)**-.5*1.2
            if self.native:
                from native import attention
                attended = attention(q,k,v)
            else:
                grouped = q.reshape(len(q), k.shape[1], -1, dim)
                scores = np.einsum('thgd,nhd->hgtn', grouped, k) * dim**-.5
                if len(x) > 1:
                    scores[..., np.arange(n)[None,:] > np.arange(start,n)[:,None]] = -np.inf
                attended = np.einsum('hgtn,nhd->thgd', softmax(scores), v)
            h = x + attended.reshape(x.shape)
            x = h + hidden(h, w, suffix, 'squared' in w)[0] @ w['G'+suffix]
            suffix = str(depth)
        cache['ids'] = ids.copy()
        return x[-1] @ w['O']

    def generate(self, prompt, length=120, temperature=.65, top_k=0, top_p=1.):
        source = chat_prompt(prompt) if self.chat and not prompt.endswith(ASSISTANT) else prompt
        ids = encode(source, self.chars, self.pairs)[-self.context:]
        cache = {}
        result = []
        for _ in range(length):
            logits = self.logits(ids, cache)
            token = sample(logits, self.rng, temperature, top_k, top_p)
            if self.chat and token in (256,257,258):
                break
            result.append(self.chars[token])
            ids = (ids + [token])[-self.context:]
        self.generated_tokens = len(result)
        return prompt + decode(result,self.chars)


def generate(path, prompt, length=120, temperature=.65):
    return Engine(path).generate(prompt, length, temperature)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', type=Path, nargs='+', metavar='PATH', help='Corpus files, directories (*.txt) or globs, then the output NPZ last')
    parser.add_argument('--data', action='append', default=[], metavar='PATH', help='Extra corpus file, directory or glob; repeatable')
    parser.add_argument('--separator', default='\n', help='Text placed between shards (use an empty string for raw concatenation)')
    parser.add_argument('--report', type=Path, help='Write shard list, vocabulary counts and held-out statistics as JSON')
    parser.add_argument('--batch', type=int, default=1, help='Random windows averaged per step')
    parser.add_argument('--seed', type=int, default=42, help='Seed for initialization and window sampling')
    parser.add_argument('--eval-tokens', type=int, default=0, help='Cap periodic validation at this many tokens (0 = all)')
    parser.add_argument('--steps', type=int, default=1500)
    parser.add_argument('--width', type=int, default=32)
    parser.add_argument('--context', type=int, default=32)
    parser.add_argument('--heads', type=int, default=1)
    parser.add_argument('--int8', action='store_true')
    parser.add_argument('--checkpoint', type=Path)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--layers', type=int, default=1)
    parser.add_argument('--merges', type=int, default=0)
    parser.add_argument('--validation', action='append', default=[], metavar='PATH', help='Held-out file, directory or glob; repeatable, kept outside the training shards')
    parser.add_argument('--modern', action='store_true')
    parser.add_argument('--clip', type=float, default=0.)
    parser.add_argument('--warmup', type=int, default=0)
    parser.add_argument('--rope', action='store_true')
    parser.add_argument('--kv-heads', type=int)
    parser.add_argument('--base', type=Path, help='Fine-tune an existing NPZ; inherits architecture and merges')
    parser.add_argument('--best', type=Path, help='Export lowest validation loss this invocation')
    parser.add_argument('--learning-rate', type=float, default=.003)
    parser.add_argument('--byte',action='store_true',help='Use UTF-8 byte BPE')
    parser.add_argument('--chat',action='store_true',help='Train on dialogue JSONL with response-only loss')
    parser.add_argument('--scaled-init',action='store_true',help='nanochat initialization: small head, zeroed residual writes')
    parser.add_argument('--qk-norm',action='store_true',help='RMS-normalize queries and keys per head')
    parser.add_argument('--relu2',action='store_true',help='Squared-ReLU MLP instead of tanh or SwiGLU')
    parser.add_argument('--embed-norm',action='store_true',help='RMS-normalize token embeddings before the blocks')
    parser.add_argument('--muon',action='store_true',help='Muon for matrices, AdamW for embeddings and head')
    parser.add_argument('--weight-decay',type=float,default=0.,help='Cosine-decayed weight decay')
    parser.add_argument('--warmdown',type=float,default=0.,help='Fraction of steps that decay to the final rate')
    parser.add_argument('--final-lr-frac',type=float,default=0.,help='Warmdown floor as a fraction of the peak rate')
    parser.add_argument('--horizon',type=int,default=None,help='Step the warmdown and decay schedules end at; stored in the checkpoint')
    args = parser.parse_args()
    output = args.paths[-1]
    corpus_paths = args.paths[:-1] + [Path(p) for p in args.data]
    if not corpus_paths:
        parser.error('Need at least one corpus path')
    if args.best and args.best.resolve() in [p.resolve() for p in (output,args.checkpoint) if p]:
        parser.error('Use separate paths for best, output and checkpoint')
    if args.resume and not args.checkpoint:
        parser.error('--resume requires --checkpoint')
    if args.resume and not args.checkpoint.exists():
        parser.error(f'--resume needs an existing checkpoint at {args.checkpoint}')
    if output.exists() or (args.checkpoint and output.resolve() == args.checkpoint.resolve()):
        parser.error('Choose a fresh output path distinct from the checkpoint')
    try:
        text, shard_sizes = shards.load(corpus_paths, args.separator)
        held_out = shards.expand(args.validation) if args.validation else []
        if held_out and {p.resolve() for p in held_out} & {p.resolve() for p in shards.expand(corpus_paths)}:
            parser.error('Keep validation outside the training set')
        validation = shards.load(args.validation, args.separator)[0] if args.validation else None
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    chars, number = shards.counts(text)
    print(f'corpus: {len(shard_sizes)} shards, {len(text)} characters, {len(chars)} vocabulary symbols')
    try:
        model = train(text, args.steps, args.width, args.context, args.heads, args.checkpoint, args.resume, args.layers, args.merges, args.modern, args.clip, args.warmup, args.rope, args.kv_heads,
                      validation=validation,
                      base=args.base, best=args.best, learning_rate=args.learning_rate, byte=args.byte, chat=args.chat,
                      scaled_init=args.scaled_init, qk_norm=args.qk_norm, relu2=args.relu2, embed_norm=args.embed_norm,
                      muon=args.muon, weight_decay=args.weight_decay, warmdown=args.warmdown, final_lr_frac=args.final_lr_frac, horizon=args.horizon,
                      batch=args.batch, seed=args.seed, eval_tokens=args.eval_tokens)
    except ValueError as error:
        sys.exit(f'tiny.py: error: {error}')
    if args.report:
        dropped = 0
        if validation is not None and not (args.byte or args.chat):
            dropped = shards.tokens(validation, chars, drop_unknown=True)[1]
        args.report.write_text(json.dumps(shards.report(shard_sizes, chars, number, held_out, dropped), indent=1, ensure_ascii=False))
    if args.int8:
        model = quantize(model)
    with output.open('xb') as file:
        np.savez(file, **model)
