"""Predictive world model + procedural skill composition (items 229/230/239).

The world model learns an order-1 Markov transition model over
abstract states from supplied sequences (with an order-2 backoff
context), reports next-state distributions with entropy as the
uncertainty measure, and rolls out most-probable futures with path
probability. Skill composition plans over a fact-based skill library:
breadth-first search over fact sets for a sequence achieving the goal,
bounded in depth and branching.
"""
import math
from collections import Counter, defaultdict, deque

MAX_SEQUENCES = 200
MAX_STEPS = 200
MAX_STATES = 256
MAX_SKILLS = 64
MAX_FACTS = 64
MAX_DEPTH = 8


def _state(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise ValueError('States must be short nonempty text.')
    return value.strip()


def _learn(spec):
    sequences = spec.get('sequences')
    if not isinstance(sequences, list) or not 1 <= len(sequences) <= MAX_SEQUENCES:
        raise ValueError('sequences must list 1 to %d state sequences.' % MAX_SEQUENCES)
    parsed = []
    states = set()
    for seq in sequences:
        if not isinstance(seq, list) or not 1 <= len(seq) <= MAX_STEPS:
            raise ValueError('Each sequence needs 1 to %d states.' % MAX_STEPS)
        row = [_state(s) for s in seq]
        states.update(row)
        if len(states) > MAX_STATES:
            raise ValueError('At most %d distinct states are supported.' % MAX_STATES)
        parsed.append(row)
    order1 = defaultdict(Counter)
    order2 = defaultdict(Counter)
    for row in parsed:
        for i in range(len(row) - 1):
            order1[row[i]][row[i + 1]] += 1
            if i >= 1:
                order2[(row[i - 1], row[i])][row[i + 1]] += 1
    return parsed, order1, order2


def _distribution(counter):
    total = sum(counter.values())
    if not total:
        return {}
    dist = {s: c / total for s, c in counter.items()}
    entropy = -sum(p * math.log2(p) for p in dist.values() if p > 0)
    return dict(dist=dist, entropy=entropy)


def predict(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    _seqs, order1, order2 = _learn(spec)
    current = spec.get('current')
    if not isinstance(current, list) or not 1 <= len(current) <= 2:
        raise ValueError('current must list the last 1 or 2 states.')
    current = [_state(s) for s in current]
    context = None
    counter = None
    if len(current) == 2 and order2.get((current[0], current[1])):
        counter = order2[(current[0], current[1])]
        context = 'order2'
    elif order1.get(current[-1]):
        counter = order1[current[-1]]
        context = 'order1'
    if counter is None:
        return dict(operation='world/predict', current=current, context=None,
                    distribution={}, entropy_bits=None, known=False)
    dist = _distribution(counter)
    ranked = sorted(dist['dist'].items(), key=lambda kv: (-kv[1], kv[0]))
    return dict(operation='world/predict', current=current, context=context,
                known=True, distribution={s: round(p, 6) for s, p in ranked},
                entropy_bits=round(dist['entropy'], 6),
                most_likely=ranked[0][0] if ranked else None)


def rollout(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    _seqs, order1, order2 = _learn(spec)
    start = _state(spec.get('start'))
    horizon = spec.get('horizon', 5)
    if isinstance(horizon, bool) or not isinstance(horizon, int) or not 1 <= horizon <= 32:
        raise ValueError('horizon must be an integer 1 to 32.')
    path = [start]
    probability = 1.0
    previous = None
    for _step in range(horizon):
        counter = None
        if previous is not None and order2.get((previous, path[-1])):
            counter = order2[(previous, path[-1])]
        elif order1.get(path[-1]):
            counter = order1[path[-1]]
        if not counter:
            break
        dist = _distribution(counter)['dist']
        nxt, p = sorted(dist.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        probability *= p
        previous = path[-1]
        path.append(nxt)
    return dict(operation='world/rollout', path=path,
                path_probability=round(probability, 6), steps=len(path) - 1)


def _fact(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('Facts must be short nonempty text.')
    return value.strip()


def plan(spec):
    """Breadth-first skill composition over fact sets (item 239)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    skills = spec.get('skills')
    if not isinstance(skills, list) or not 1 <= len(skills) <= MAX_SKILLS:
        raise ValueError('skills must list 1 to %d entries.' % MAX_SKILLS)
    parsed_skills = []
    all_facts = set()
    for entry in skills:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Each skill needs a name with preconditions/effects.')
        name = _state(entry['name'])
        pre = entry.get('preconditions') or []
        eff = entry.get('effects') or []
        if not isinstance(pre, list) or not isinstance(eff, list) \
                or len(pre) + len(eff) > MAX_FACTS:
            raise ValueError('Skill precondition/effect lists are within bounds.')
        pre_set = frozenset(_fact(f) for f in pre)
        eff_set = frozenset(_fact(f) for f in eff)
        all_facts |= pre_set | eff_set
        parsed_skills.append((name, pre_set, eff_set))
    initial = spec.get('initial') or []
    goal = spec.get('goal') or []
    if not isinstance(initial, list) or not isinstance(goal, list):
        raise ValueError('initial and goal must be fact lists.')
    initial_set = frozenset(_fact(f) for f in initial)
    goal_set = frozenset(_fact(f) for f in goal)
    all_facts |= initial_set | goal_set
    if len(all_facts) > MAX_FACTS:
        raise ValueError('At most %d distinct facts are supported.' % MAX_FACTS)
    parsed_skills.sort(key=lambda item: item[0])
    if goal_set <= initial_set:
        return dict(operation='world/plan', found=True, steps=[], initial=list(initial_set))
    queue = deque()
    queue.append((initial_set, []))
    visited = {initial_set}
    expansions = 0
    while queue and expansions <= 20000:
        facts, steps = queue.popleft()
        expansions += 1
        if len(steps) >= MAX_DEPTH:
            continue
        for name, pre, eff in parsed_skills:
            if pre <= facts:
                new_facts = facts | eff
                new_steps = steps + [name]
                if goal_set <= new_facts:
                    return dict(operation='world/plan', found=True, steps=new_steps,
                                expansions=expansions)
                if new_facts not in visited:
                    visited.add(new_facts)
                    queue.append((new_facts, new_steps))
    return dict(operation='world/plan', found=False, steps=None,
                expansions=expansions,
                note='No plan within depth %d over monotone (add-only) effects.' % MAX_DEPTH)


_OPERATIONS = {'predict': predict, 'rollout': rollout, 'plan': plan}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'predict')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown world-model operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
