"""Combine semantic features with sparse training-corpus word associations."""

from functools import lru_cache
import numpy as np
import choice09
from extract06 import stem

BANK = choice09.ROOT / "Grove-Association-v0.10.npz"
MODEL = choice09.ROOT / "Grove-Choice-v0.10.npz"
STOP = choice09.STOP | set(
    "most following best likely example describes these one all could can should may about more than into other their its some also such".split()
)


def terms(text):
    return {stem(t) for t in choice09.words(text)[:100] if len(t) > 2 and t not in STOP}


@lru_cache(maxsize=1)
def bank():
    with np.load(BANK, allow_pickle=False) as f:
        return {w: i for i, w in enumerate(f["words"].tolist())}, f["keys"], f["counts"], f["freq"]


def association(q, a):
    vocab, keys, counts, freq = bank()
    width = len(vocab)
    left = np.array(sorted(vocab[t] for t in q if t in vocab), dtype=np.int64)
    right = np.array(sorted(vocab[t] for t in a if t in vocab), dtype=np.int64)
    if not len(right):
        return [0.0] * 12
    f = freq[right]
    out = [np.log1p(f.min()), np.log1p(f.mean()), len(right) / max(1, len(a))]
    if not len(left):
        return out + [0.0] * 9
    index = np.minimum(left[:, None], right) * width + np.maximum(left[:, None], right)
    loc = np.minimum(keys.searchsorted(index), len(keys) - 1)
    hits = np.where(keys[loc] == index, counts[loc], 0).astype("f")
    sim = hits / np.sqrt(freq[left, None] * f)
    for score in (np.log1p(hits), sim, hits / np.maximum(f, 1)):
        out.extend([score.max(), score.max(0).mean(), score.max(1).mean()])
    return out


def features(q, a):
    base = choice09.features(q, a)
    query = terms(q)
    options = [terms(s) for s in a]
    common = set.intersection(*options)
    raw = np.asarray([association(query, (t - common) - query) for t in options], dtype="f")
    d = raw - raw.mean(0)
    return np.column_stack([base, raw, d, d / (raw.std(0) + 0.001)])


@lru_cache(maxsize=1)
def weights():
    with np.load(MODEL, allow_pickle=False) as f:
        return dict(f)


def predict(q, a):
    x = features(q, a)
    w = weights()
    z = np.clip((x - w["mean"]) / w["std"], -6, 6)
    scores = np.tanh(z @ w["hidden"] + w["bias"]) @ w["out"]
    return int((scores + choice09.scores(x[:, : len(choice09.weights()["mean"])]) * 0.5).argmax())


def respond(text):
    q, *a = map(str.strip, text.split("|"))
    if not q or not 2 <= len(a) <= 8 or not all(a):
        return "Use /choose question | option A | option B (up to 8 options)"
    i = predict(q, a)
    return f"Experimental choice {i+1}: {a[i]}"
