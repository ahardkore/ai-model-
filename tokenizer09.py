"""Word-frequency BPE training with byte fallback and native-compatible merge ranks."""

from collections import Counter, defaultdict
import heapq, re
from dialogue import BYTE_VOCAB, MARKERS
from language import replace_pair


def fit(lines, merges):
    # Count each distinct pretok once, weighting its updates by corpus frequency.
    frequencies = Counter(
        word.encode() for line in lines for word in re.findall(r" ?\w+| ?[^\w\s]+|\s", line)
    )
    vocab = BYTE_VOCAB + MARKERS
    sequences = {word: list(word) for word in frequencies}
    positions = defaultdict(set)
    counts = Counter()
    heap = []
    pairs = []

    def update(word, direction, changed):
        tokens = sequences[word]
        for pair in zip(tokens, tokens[1:]):
            if direction == 1:
                positions[pair].add(word)
            else:
                positions[pair].discard(word)
            counts[pair] += direction * frequencies[word]
            changed.add(pair)

    changed = set()
    for word in frequencies:
        update(word, 1, changed)
    while len(pairs) < merges:
        for pair in changed:
            if counts[pair] > 1:
                heapq.heappush(heap, (-counts[pair], pair))
        changed.clear()
        while heap:
            neg, pair = heapq.heappop(heap)
            if counts[pair] == -neg:
                break
        else:
            break
        a, b = pair
        for word in list(positions[pair]):
            update(word, -1, changed)
            sequences[word] = replace_pair(sequences[word], pair, len(vocab))
            update(word, 1, changed)
        pairs.append(pair)
        vocab.append(vocab[a] + vocab[b])
    return vocab, pairs


class Encoder:
    def __init__(self, pairs):
        self.ranks = {tuple(p): i + 259 for i, p in enumerate(pairs)}

    def __call__(self, text):
        # Neighbor heap rather than rescanning the whole input once per merge.
        ids = [b + 227 if 29 <= b <= 31 else b for b in text.encode()]
        size = len(ids)
        prev = list(range(-1, size - 1))
        nxt = list(range(1, size + 1))
        heap = []

        def add(i):
            if i >= 0 and nxt[i] < size:
                rank = self.ranks.get((ids[i], ids[nxt[i]]))
                if rank is not None:
                    heapq.heappush(heap, (rank, i, nxt[i]))

        for i in range(size):
            add(i)
        while heap:
            rank, i, j = heapq.heappop(heap)
            if nxt[i] != j or self.ranks.get((ids[i], ids[j])) != rank:
                continue
            ids[i] = rank
            ids[j] = -1
            nxt[i] = nxt[j]
            if nxt[i] < size:
                prev[nxt[i]] = i
            add(prev[i])
            add(i)
        return [i for i in ids if i >= 0]
