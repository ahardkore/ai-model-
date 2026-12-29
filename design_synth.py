"""Engineering design synthesis, style mixing, world-building (249/251/252).

Design synthesis searches a component catalog for a subset meeting
declared parameter constraints at low cost (greedy add-by-improvement,
then redundancy pruning — deterministic). Style mixing blends style
profiles and scores coherence/aesthetic balance transparently.
World-building assembles a consistent world bible (entities, rules,
timeline) from structured facts and reports contradictions against
declared functional predicates.
"""
import hashlib
import math
import os
from pathlib import Path

MAX_COMPONENTS = 256
MAX_PARAMS = 32
MAX_FACTS = 1024


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise ValueError('%s must be a finite number.' % label)
    return float(value)


def _bounds(raw, label):
    if not isinstance(raw, dict) or len(raw) > MAX_PARAMS:
        raise ValueError('%s must map at most %d parameters.' % (label, MAX_PARAMS))
    parsed = {}
    for param, rule in raw.items():
        param = _text(param, 'parameter')
        if not isinstance(rule, dict):
            raise ValueError('Parameter rules need min/max.')
        lo = rule.get('min')
        hi = rule.get('max')
        parsed[param] = (None if lo is None else _number(lo, 'min'),
                         None if hi is None else _number(hi, 'max'))
        if parsed[param][0] is not None and parsed[param][1] is not None \
                and parsed[param][0] > parsed[param][1]:
            raise ValueError('Parameter min must not exceed max.')
    return parsed


def synthesize(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    constraints = _bounds(spec.get('constraints') or {}, 'constraints')
    if not constraints:
        raise ValueError('constraints must declare at least one parameter bound.')
    targets = {}
    raw_targets = spec.get('targets') or {}
    if not isinstance(raw_targets, dict) or len(raw_targets) > MAX_PARAMS:
        raise ValueError('targets must map at most %d parameters.' % MAX_PARAMS)
    for param, value in raw_targets.items():
        targets[_text(param, 'parameter')] = _number(value, 'target')
    components = spec.get('components')
    if not isinstance(components, list) or not 1 <= len(components) <= MAX_COMPONENTS:
        raise ValueError('components must list 1 to %d entries.' % MAX_COMPONENTS)
    parsed = []
    seen = set()
    for entry in components:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Components need names and provides/cost.')
        name = _text(entry['name'], 'component')
        if name in seen:
            raise ValueError('Component names must be unique.')
        seen.add(name)
        provides = entry.get('provides') or {}
        if not isinstance(provides, dict) or len(provides) > MAX_PARAMS:
            raise ValueError('provides must map at most %d parameters.' % MAX_PARAMS)
        parsed_provide = {_text(k, 'parameter'): _number(v, 'provided value')
                          for k, v in provides.items()}
        cost = _number(entry.get('cost', 1.0), 'component cost')
        if cost < 0:
            raise ValueError('Component costs must be nonnegative.')
        parsed.append(dict(name=name, provides=parsed_provide, cost=cost))
    base = {_text(k, 'base parameter'): _number(v, 'base value')
            for k, v in (spec.get('base') or {}).items()}

    def evaluate(chosen):
        totals = dict(base)
        cost = 0.0
        for comp in chosen:
            cost += comp['cost']
            for param, value in comp['provides'].items():
                totals[param] = totals.get(param, 0.0) + value
        penalty = 0.0
        for param, (lo, hi) in constraints.items():
            value = totals.get(param, 0.0)
            if lo is not None and value < lo:
                penalty += (lo - value) ** 2
            if hi is not None and value > hi:
                penalty += (value - hi) ** 2
        for param, target in targets.items():
            penalty += (totals.get(param, 0.0) - target) ** 2
        return penalty, cost, totals

    chosen = []
    best_penalty, _c, _t = evaluate(chosen)
    improved = True
    while improved:
        improved = False
        best_candidate = None
        best_key = None
        for comp in parsed:
            if comp in chosen:
                continue
            penalty, cost, _tot = evaluate(chosen + [comp])
            key = (round(penalty, 9), round(cost, 9), comp['name'])
            if penalty < best_penalty - 1e-12 and (best_key is None or key < best_key):
                best_key = key
                best_candidate = comp
        if best_candidate is not None:
            chosen.append(best_candidate)
            best_penalty = best_key[0]
            improved = True
    # Prune redundant components (removal does not worsen penalty).
    pruned = True
    while pruned:
        pruned = False
        for comp in list(chosen):
            trial = [c for c in chosen if c is not comp]
            penalty, _cost, _tot = evaluate(trial)
            if penalty <= best_penalty + 1e-12:
                chosen = trial
                best_penalty = penalty
                pruned = True
    penalty, cost, totals = evaluate(chosen)
    report = {}
    for param, (lo, hi) in constraints.items():
        value = totals.get(param, 0.0)
        report[param] = dict(value=round(value, 6), min=lo, max=hi,
                             satisfied=(lo is None or value >= lo)
                             and (hi is None or value <= hi))
    return dict(operation='design/synthesize',
                components=[c['name'] for c in sorted(chosen, key=lambda c: c['name'])],
                total_cost=round(cost, 6), penalty=round(penalty, 6),
                parameters={k: round(v, 6) for k, v in totals.items()},
                constraints=report,
                satisfied=all(r['satisfied'] for r in report.values()))


def style(spec):
    """Blend style profiles; coherence/aesthetic balance scores (249/252)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    styles = spec.get('styles')
    if not isinstance(styles, dict) or not 1 <= len(styles) <= 32:
        raise ValueError('styles must map 1 to 32 names to feature maps.')
    parsed = {}
    for name, features in styles.items():
        name = _text(name, 'style')
        if not isinstance(features, dict) or not features or len(features) > 32:
            raise ValueError('Each style needs 1 to 32 features.')
        parsed[name] = {}
        for dim, value in features.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or not 0 <= float(value) <= 1:
                raise ValueError('Style features must be between 0 and 1.')
            parsed[name][_text(dim, 'style feature')] = float(value)
    blend = spec.get('blend') or {}
    if not isinstance(blend, dict) or not blend:
        raise ValueError('blend must give positive weights per style.')
    weights = {}
    for name, weight in blend.items():
        if name not in parsed:
            raise ValueError('blend weights must name declared styles.')
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                or not math.isfinite(weight) or float(weight) < 0:
            raise ValueError('Blend weights must be nonnegative numbers.')
        weights[name] = float(weight)
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise ValueError('Blend weights must have positive total.')
    dims = sorted({d for s in parsed.values() for d in s})
    mixed = {}
    for dim in dims:
        num = sum(weights.get(name, 0.0) * parsed[name].get(dim, 0.0) for name in parsed)
        den = sum(weights.get(name, 0.0) for name in weights if dim in parsed[name])
        mixed[dim] = round(num / den, 6) if den else 0.0
    values = list(mixed.values())
    mean = sum(values) / len(values) if values else 0.0
    variance = sum((v - mean) ** 2 for v in values) / len(values) if values else 0.0
    return dict(operation='design/style', blended=mixed,
                coherence=round(max(0.0, 1 - math.sqrt(variance) * 2), 6),
                balance=round(max(0.0, 1 - abs(mean - 0.5) * 2), 6),
                mean_intensity=round(mean, 6),
                note='Coherence/balance are transparent proxies over the '
                     'declared features, not aesthetic judgements.')


def worldbuild(spec):
    """Assemble a consistent world bible from structured facts (252)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    facts = spec.get('facts')
    if not isinstance(facts, list) or not 1 <= len(facts) <= MAX_FACTS:
        raise ValueError('facts must list 1 to %d entries.' % MAX_FACTS)
    parsed = []
    for entry in facts:
        if not isinstance(entry, dict) or not all(k in entry for k in ('subject', 'predicate', 'object')):
            raise ValueError('Facts need subject/predicate/object.')
        parsed.append(dict(subject=_text(entry['subject'], 'subject'),
                           predicate=_text(entry['predicate'], 'predicate'),
                           object=_text(entry['object'], 'object'),
                           at=entry.get('at')))
    functional = spec.get('functional_predicates') or []
    if not isinstance(functional, list) or len(functional) > 64:
        raise ValueError('functional_predicates must list at most 64 names.')
    functional = {_text(p, 'predicate') for p in functional}
    contradictions = []
    grouped = {}
    for fact in parsed:
        key = (fact['subject'], fact['predicate'])
        grouped.setdefault(key, []).append(fact)
    for (subject, predicate), group in sorted(grouped.items()):
        if predicate in functional:
            objects = {g['object'] for g in group}
            if len(objects) > 1:
                contradictions.append(dict(subject=subject, predicate=predicate,
                                           values=sorted(objects)))
    entities = sorted({f['subject'] for f in parsed} | {f['object'] for f in parsed})
    timeline = [dict(at=f['at'], text='%s %s %s' % (f['subject'], f['predicate'], f['object']))
                for f in parsed if isinstance(f['at'], (int, float))]
    timeline.sort(key=lambda item: item['at'])
    lines = ['# World bible', '', 'Entities: ' + ', '.join(entities), '', 'Facts:']
    for fact in parsed:
        at = ' (%s)' % fact['at'] if fact['at'] is not None else ''
        lines.append('- %s %s %s%s' % (fact['subject'], fact['predicate'], fact['object'], at))
    if contradictions:
        lines += ['', 'Contradictions:']
        for item in contradictions:
            lines.append('- %s %s has multiple values: %s'
                         % (item['subject'], item['predicate'], ', '.join(item['values'])))
    text = '\n'.join(lines) + '\n'
    return dict(operation='design/worldbuild', entities=entities,
                fact_count=len(parsed), contradictions=contradictions,
                timeline=timeline, bible=text[:20000])


def _write_private(target, data):
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def write_world(path, spec):
    """Render a world bible to path (mode 0600); return its record."""
    result = worldbuild(spec)
    data = result['bible'].encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target, data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                contradictions=result['contradictions'])


_OPERATIONS = {'synthesize': synthesize, 'style': style, 'worldbuild': worldbuild}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'synthesize')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown design operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
