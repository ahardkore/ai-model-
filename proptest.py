"""Seeded property-based checking with shrinking (foundation audit #28).

A small, dependency-free property checker for Grove's own test suites:
strategies draw values from a seeded RNG, ``check`` runs a predicate
(may raise — an exception is a failure) over bounded iterations, and on
the first failure greedily shrinks the counterexample toward simpler
values (toward range bounds, shorter strings/lists, simpler elements)
while it still fails. Deterministic per seed: rerunning with the same
seed reproduces the same draws and the same shrunk counterexample.
Complements ``fuzz_parsers`` (structural mutation fuzzing) with
value-level properties; neither chooses what the invariants should be.
"""
import random

DEFAULT_SEED = 20261229
MAX_ITERATIONS = 100_000


class Strategy:
    """A value generator plus a shrink-candidate generator."""

    def draw(self, rng):
        raise NotImplementedError

    def shrink(self, value):
        """Yield simpler candidates, simplest first; may be empty."""
        return iter(())


class _Integers(Strategy):
    def __init__(self, low, high):
        self.low, self.high = low, high

    def draw(self, rng):
        return rng.randint(self.low, self.high)

    def shrink(self, value):
        seen = {value}
        candidates = [self.low]
        step = value - self.low
        while step > 1:
            step //= 2
            candidates.append(self.low + step)
        candidates.append(value - 1)
        for candidate in candidates:
            if self.low <= candidate <= self.high and candidate not in seen:
                seen.add(candidate)
                yield candidate


class _Booleans(Strategy):
    def draw(self, rng):
        return rng.random() < 0.5

    def shrink(self, value):
        if value:
            yield False


class _Texts(Strategy):
    def __init__(self, alphabet, max_len, min_len=0):
        self.alphabet, self.max_len, self.min_len = alphabet, max_len, min_len
        self.first = alphabet[0] if alphabet else 'a'

    def draw(self, rng):
        length = rng.randint(self.min_len, self.max_len)
        return ''.join(rng.choice(self.alphabet) for _ in range(length))

    def shrink(self, value):
        candidates = []
        if len(value) > self.min_len:
            candidates.append(value[:self.min_len])
            candidates.append(value[:len(value) // 2])
            candidates.append(value[:-1])
            candidates.append(value[1:])
            for index, char in enumerate(value):
                if char != self.first:
                    candidates.append(value[:index] + self.first + value[index + 1:])
        seen = {value}
        for candidate in candidates:
            if len(candidate) >= self.min_len and candidate not in seen:
                seen.add(candidate)
                yield candidate


class _Lists(Strategy):
    def __init__(self, items, max_len, min_len=0):
        self.items, self.max_len, self.min_len = items, max_len, min_len

    def draw(self, rng):
        length = rng.randint(self.min_len, self.max_len)
        return [self.items.draw(rng) for _ in range(length)]

    def shrink(self, value):
        candidates = []
        if len(value) > self.min_len:
            candidates.append(value[:self.min_len])
            candidates.append(value[:len(value) // 2])
            candidates.append(value[:-1])
            candidates.append(value[1:])
            for index in range(len(value)):
                candidates.append(value[:index] + value[index + 1:])
                for simpler in self.items.shrink(value[index]):
                    candidates.append(value[:index] + [simpler] + value[index + 1:])
                    break  # one simpler variant per element keeps the queue bounded
        seen = set()
        for candidate in candidates:
            if len(candidate) >= self.min_len:
                marker = repr(candidate)
                if marker not in seen:
                    seen.add(marker)
                    yield candidate


class _Sampled(Strategy):
    def __init__(self, choices):
        self.choices = list(choices)

    def draw(self, rng):
        return rng.choice(self.choices)


def integers(low, high):
    if low > high:
        raise ValueError('Integer range is empty.')
    return _Integers(low, high)


def booleans():
    return _Booleans()


def texts(alphabet='ab', max_len=16, min_len=0):
    if not alphabet or max_len < min_len:
        raise ValueError('Invalid text strategy bounds.')
    return _Texts(alphabet, max_len, min_len)


def lists_of(items, max_len=16, min_len=0):
    if max_len < min_len:
        raise ValueError('Invalid list strategy bounds.')
    return _Lists(items, max_len, min_len)


def sampled(choices):
    if not choices:
        raise ValueError('Sampled strategy needs at least one choice.')
    return _Sampled(choices)


def _evaluate(predicate, value):
    try:
        return bool(predicate(value)), None
    except Exception as exc:  # an exception is a property failure
        return False, '%s: %s' % (type(exc).__name__, exc)


def _shrink(strategy, predicate, value, max_steps):
    current = value
    steps = 0
    improved = True
    while improved and steps < max_steps:
        improved = False
        for candidate in strategy.shrink(current):
            steps += 1
            if steps >= max_steps:
                break
            ok, _error = _evaluate(predicate, candidate)
            if not ok:
                current = candidate
                improved = True
                break
    return current


def check(strategy, predicate, *, seed=DEFAULT_SEED, iterations=100,
          max_shrink_steps=1000):
    """Run ``predicate`` over seeded draws; shrink the first failure."""
    if not callable(predicate):
        raise ValueError('Property must be callable.')
    if isinstance(iterations, bool) or not isinstance(iterations, int) \
            or not 1 <= iterations <= MAX_ITERATIONS:
        raise ValueError('Iterations must be between 1 and %d.' % MAX_ITERATIONS)
    rng = random.Random(seed)
    for run in range(1, iterations + 1):
        value = strategy.draw(rng)
        ok, error = _evaluate(predicate, value)
        if not ok:
            shrunk = _shrink(strategy, predicate, value, max_shrink_steps)
            return dict(ok=False, seed=seed, iterations_run=run,
                        counterexample=value, shrunk=shrunk, error=error)
    return dict(ok=True, seed=seed, iterations_run=iterations,
                counterexample=None, shrunk=None, error=None)
