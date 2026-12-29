from collections import Counter
from dialogue import BYTE_VOCAB, MARKERS, byte_mode, chat_mode, symbols
import numpy as np


def replace_pair(ids, pair, token):
    out = []
    i = 0
    while i < len(ids):
        if i+1 < len(ids) and (ids[i], ids[i+1]) == pair:
            out.append(token)
            i += 2
        else:
            out.append(ids[i])
            i += 1
    return out


def fit(text, merges, byte=False, chat=False):
    if byte or chat:
        text = symbols(text, chat)
        vocab = BYTE_VOCAB + (MARKERS if chat else [])
    else:
        vocab = sorted(set(text))
    index = {c:i for i,c in enumerate(vocab)}
    ids = [index[c] for c in text]
    pairs = []
    for _ in range(merges):
        if len(ids) < 4:
            break
        counts = Counter((a,b) for a,b in zip(ids,ids[1:], strict=False) if not chat or
                         (a not in (256,257,258) and b not in (256,257,258)))
        if not counts:
            break
        pair, count = counts.most_common(1)[0]
        if count < 2:
            break
        pairs.append(pair)
        ids = replace_pair(ids, pair, len(vocab))
        vocab.append(vocab[pair[0]] + vocab[pair[1]])
    return vocab, pairs, np.array(ids)


def encode(text, vocab, pairs):
    if byte_mode(vocab):
        text = symbols(text, chat_mode(vocab))
    base = len(vocab)-len(pairs)
    index = {c:i for i,c in enumerate(vocab[:base])}
    if not text or set(text)-index.keys():
        raise ValueError('Use nonempty text containing only training characters')
    ids = [index[c] for c in text]
    for token, pair in enumerate(pairs, base):
        ids = replace_pair(ids, tuple(pair), token)
    return ids


def sample(logits, rng, temperature, top_k, top_p):
    if not np.isfinite(temperature) or temperature < 0 or top_k < 0 or not 0 < top_p <= 1:
        raise ValueError('Require finite temperature >= 0, top-k >= 0 and 0 < top-p <= 1')
    if not temperature:
        return logits.argmax()
    order = np.argsort(-logits)[:top_k or None]
    p = np.exp((logits[order]-logits.max())/temperature)
    p /= p.sum()
    p[np.cumsum(p)-p >= top_p] = 0
    return rng.choice(order, p=p/p.sum())
