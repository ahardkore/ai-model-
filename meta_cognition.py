"""Meta-reasoning, working memory, cognitive load, self-explanation (220-222/277/284/285/289).

Present-scope metacognition as explicit bookkeeping: UCB strategy
selection over tracked outcomes (289 meta-learning of strategies),
a working-memory load model with chunking (222), cognitive-load
estimation with attention allocation (221/284), and structured
self-explanation with provenance coverage (277/285). All inputs are
records the caller supplies; nothing here introspects a live mind.
"""
import math

MAX_RECORDS = 512
MAX_ITEMS = 128
MAX_SUBTASKS = 32
DEFAULT_CAPACITY = 4


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _count(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('%s must be a nonnegative integer.' % label)
    return value


def strategy(spec):
    """Pick a reasoning strategy by UCB1 over tracked success records."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    strategies = spec.get('strategies')
    if not isinstance(strategies, list) or not 1 <= len(strategies) <= 32:
        raise ValueError('strategies must list 1 to 32 names.')
    names = [_text(s, 'strategy') for s in strategies]
    if len(set(names)) != len(names):
        raise ValueError('Strategy names must be unique.')
    records = spec.get('records') or []
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError('records must list at most %d outcomes.' % MAX_RECORDS)
    trials = {n: 0 for n in names}
    successes = {n: 0.0 for n in names}
    for record in records:
        if not isinstance(record, dict) or record.get('strategy') not in trials:
            raise ValueError('Each record needs a declared strategy and outcome.')
        trials[record['strategy']] += 1
        outcome = record.get('outcome', 0)
        if isinstance(outcome, bool) or not isinstance(outcome, (int, float)) \
                or not math.isfinite(outcome):
            raise ValueError('Outcomes must be finite numbers.')
        successes[record['strategy']] += float(outcome)
    total = sum(trials.values())
    scored = []
    for name in names:
        if trials[name] == 0:
            score = float('inf')
        elif total == 0:
            score = 0.0
        else:
            mean = successes[name] / trials[name]
            score = mean + math.sqrt(2 * math.log(max(2, total)) / trials[name])
        scored.append((name, score, trials[name]))
    scored.sort(key=lambda item: (-(item[1] if math.isfinite(item[1]) else 1e18), item[0]))
    best_name, best_score, _t = scored[0]
    return dict(operation='meta/strategy', chosen=best_name,
                chosen_score=None if math.isinf(best_score) else round(best_score, 6),
                exploration_needed=trials[best_name] == 0,
                ranking=[dict(strategy=n, trials=t,
                              mean=round(successes[n] / t, 6) if t else None,
                              ucb=None if math.isinf(s) else round(s, 6))
                         for n, s, t in scored],
                total_trials=total)


def memory(spec):
    """Working-memory load with and without chunking (capacity slots)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    items = spec.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError('items must list 1 to %d names.' % MAX_ITEMS)
    labels = [_text(i, 'item') for i in items]
    capacity = spec.get('capacity', DEFAULT_CAPACITY)
    if isinstance(capacity, bool) or not isinstance(capacity, int) \
            or not 1 <= capacity <= 16:
        raise ValueError('capacity must be an integer 1 to 16 slots.')
    chunks = spec.get('chunks') or []
    if not isinstance(chunks, list) or len(chunks) > MAX_ITEMS:
        raise ValueError('chunks must list at most %d groups.' % MAX_ITEMS)
    covered = []
    for chunk in chunks:
        if not isinstance(chunk, list) or not chunk:
            raise ValueError('Each chunk must be a nonempty list of items.')
        members = [_text(i, 'chunk item') for i in chunk]
        for member in members:
            if member not in labels:
                raise ValueError('Chunk items must be among the declared items.')
            covered.append(member)
    unchunked_load = len(labels)
    chunked_load = len(chunks) + (unchunked_load - len(covered))
    return dict(operation='meta/memory', capacity=capacity,
                unchunked_load=unchunked_load,
                unchunked_overflow=unchunked_load > capacity,
                chunked_load=chunked_load,
                chunked_overflow=chunked_load > capacity,
                slots_saved=unchunked_load - chunked_load,
                duplicate_chunk_items=len(covered) != len(set(covered)))


def load(spec):
    """Estimate cognitive load and allocate an attention budget."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    subtasks = spec.get('subtasks')
    if not isinstance(subtasks, list) or not 1 <= len(subtasks) <= MAX_SUBTASKS:
        raise ValueError('subtasks must list 1 to %d entries.' % MAX_SUBTASKS)
    parsed = []
    for entry in subtasks:
        if not isinstance(entry, dict):
            raise ValueError('Each subtask needs name/elements/interactions/importance.')
        name = _text(entry.get('name'), 'subtask')
        elements = _count(entry.get('elements'), 'elements')
        interactions = _count(entry.get('interactions'), 'interactions')
        importance = entry.get('importance', 1)
        if isinstance(importance, bool) or not isinstance(importance, (int, float)) \
                or not math.isfinite(importance) or importance < 0:
            raise ValueError('importance must be a nonnegative number.')
        parsed.append((name, elements, interactions, float(importance)))
    budget = spec.get('budget', 100)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) \
            or not math.isfinite(budget) or budget <= 0:
        raise ValueError('budget must be a positive number.')
    scored = []
    for name, elements, interactions, importance in parsed:
        # Intrinsic load proxy: elements to hold times their interactions.
        demand = elements * (1 + interactions) * (0.5 + importance)
        scored.append((name, demand, importance))
    total_demand = sum(d for _n, d, _i in scored) or 1.0
    allocations = {name: round(budget * d / total_demand, 4) for name, d, _i in scored}
    peak = max(scored, key=lambda item: item[1])
    return dict(operation='meta/load',
                load_index=round(total_demand, 4),
                budget=budget, allocations=allocations, peak_subtask=peak[0],
                overloaded=peak[1] > budget,
                note='Demand is a transparent proxy (elements x interaction x '
                     'importance), not a measurement of a mind.')


def explain(spec):
    """Structured self-explanation with provenance coverage (277/285)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    decision = _text(spec.get('decision'), 'decision')
    factors = spec.get('factors') or []
    if not isinstance(factors, list) or len(factors) > 64:
        raise ValueError('factors must list at most 64 entries.')
    parsed = []
    total_weight = 0.0
    covered_weight = 0.0
    for factor in factors:
        if not isinstance(factor, dict):
            raise ValueError('Each factor needs name/evidence and optional weight.')
        name = _text(factor.get('name'), 'factor')
        weight = factor.get('weight', 1.0)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                or not math.isfinite(weight) or weight < 0:
            raise ValueError('Factor weights must be nonnegative numbers.')
        evidence = factor.get('evidence')
        has_evidence = isinstance(evidence, str) and bool(evidence.strip())
        parsed.append(dict(name=name, weight=float(weight), has_evidence=has_evidence))
        total_weight += float(weight)
        if has_evidence:
            covered_weight += float(weight)
    alternatives = spec.get('alternatives') or []
    if not isinstance(alternatives, list) or len(alternatives) > 32:
        raise ValueError('alternatives must list at most 32 names.')
    alt_names = [_text(a, 'alternative') for a in alternatives]
    coverage = round(covered_weight / total_weight, 4) if total_weight else 0.0
    dominant = sorted(parsed, key=lambda f: -f['weight'])[:3]
    return dict(operation='meta/explain', decision=decision,
                dominant_factors=[f['name'] for f in dominant],
                provenance_coverage=coverage,
                unevidenced=[f['name'] for f in parsed if not f['has_evidence']],
                alternatives_considered=alt_names,
                introspection_note='Coverage measures stated evidence, not '
                                   'accuracy; unevidenced factors are flagged, '
                                   'not silently trusted.')


_OPERATIONS = {'strategy': strategy, 'memory': memory, 'load': load, 'explain': explain}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'strategy')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown meta-cognition operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
