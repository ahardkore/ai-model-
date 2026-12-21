"""Multi-shard text corpora with a character vocabulary built across every shard.

A corpus is a list of files, directories (their ``*.txt`` files, recursively) or
glob patterns, read in the order given. Shards are joined with a separator, so a
corpus with three shards and a corpus with one file holding the same text give
the same vocabulary, counts and token stream.
"""
import glob
from pathlib import Path
import numpy as np

GLOB_CHARS = frozenset('*?[')


def expand(paths):
    """Resolve files, directories and globs to files, keeping argument order."""
    found, seen = [], set()
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            matches = sorted(path.rglob('*.txt'))
        elif path.exists():
            matches = [path]
        elif GLOB_CHARS & set(str(raw)):
            matches = [Path(p) for p in sorted(glob.glob(str(raw), recursive=True))]
        else:
            raise FileNotFoundError(f'No corpus file at {raw}')
        if not matches:
            raise ValueError(f'No corpus files match {raw}')
        for match in matches:
            if match.is_file() and match.resolve() not in seen:
                seen.add(match.resolve())
                found.append(match)
    if not found:
        raise ValueError('Need at least one corpus file')
    return found


def load(paths, separator='\n'):
    """Return (text, shards): non-empty shards joined by ``separator``.

    ``shards`` lists (path, characters) for each file that contributed text.
    """
    shards = [(path, path.read_text(encoding='utf8')) for path in expand(paths)]
    shards = [(path, text) for path, text in shards if text]
    if not shards:
        raise ValueError('Corpus files are all empty')
    text = separator.join(body for _, body in shards)
    return text, [(str(path), len(body)) for path, body in shards]


def _points(text):
    return np.frombuffer(text.encode('utf-32-le'), dtype='<u4')


def counts(text):
    """Sorted vocabulary and the number of occurrences of each character."""
    if not text:
        raise ValueError('Need at least one character')
    unique, number = np.unique(_points(text), return_counts=True)
    return [chr(code) for code in unique], number


def token_dtype(size):
    """Smallest unsigned type that stores every index of a vocabulary this size."""
    return np.uint16 if size <= 65536 else np.uint32


def tokens(text, chars, drop_unknown=False):
    """Map text to indices in ``chars`` without a Python list of ints.

    Unknown characters raise, so a corpus cannot silently change the vocabulary.
    With ``drop_unknown`` (held-out text only) they are removed and counted.
    """
    points = _points(text)
    largest = max(int(points.max()) if len(points) else 0, max(map(ord, chars)))
    lookup = np.full(largest+1, -1, dtype=np.int64)
    lookup[[ord(c) for c in chars]] = np.arange(len(chars))
    ids = lookup[points]
    missing = ids < 0
    dropped = int(missing.sum())
    if dropped and not drop_unknown:
        unknown = sorted(set(chr(c) for c in points[missing][:10000]))
        raise ValueError(f'Corpus has characters outside the vocabulary: {unknown[:20]}')
    if drop_unknown:
        ids = ids[~missing]
    if not len(ids):
        raise ValueError('Need at least one encoded token')
    return ids.astype(token_dtype(len(chars))), dropped


def report(shards, chars, number, held_out=(), dropped=0):
    """JSON-serialisable summary of the shards and the vocabulary they built."""
    return dict(
        shards=[dict(path=path, characters=size) for path, size in shards],
        vocabulary=len(chars),
        characters=int(np.sum(number)),
        counts={c: int(n) for c, n in zip(chars, number)},
        held_out=[str(p) for p in held_out],
        dropped_held_out=dropped,
    )
