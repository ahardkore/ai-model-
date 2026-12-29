"""Ideation, blending, goals, curiosity agenda, reformulation (225/246/248/254-258/260).

Combinatorial creativity with transparent scoring: candidate ideas are
combinations over declared axes; novelty is distance to the existing
corpus, convergent value is a caller-weighted score, and selection
balances both (greedy maximin diversity over the valued shortlist).
Conceptual blending merges two input spaces with clash reporting.
Goal invention combines resources/interests; the curiosity agenda
orders topics by uncertainty (UCB-style) discounted by unresolved
prerequisites. Reformulation applies named operators to a problem
record. All deterministic under an explicit seed.
"""
import itertools
import random

MAX_AXES = 8
MAX_VALUES = 32
MAX_COMBOS = 20000
MAX_ITEMS = 512


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _seed(spec):
    seed = spec.get('seed', 0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError('seed must be an integer.')
    return seed


def _axes(spec):
    axes = spec.get('axes')
    if not isinstance(axes, dict) or not 1 <= len(axes) <= MAX_AXES:
        raise ValueError('axes must map 1 to %d names to value lists.' % MAX_AXES)
    parsed = {}
    total = 1
    for axis, values in axes.items():
        axis = _text(axis, 'axis')
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_VALUES:
            raise ValueError('Each axis needs 1 to %d values.' % MAX_VALUES)
        vals = []
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                raise ValueError('Axis values must be text or numbers.')
            vals.append(v)
        if len({str(v) for v in vals}) != len(vals):
            raise ValueError('Axis values must be unique.')
        parsed[axis] = vals
        total *= len(vals)
    return parsed, total


def _distance(a, b, axes):
    if not axes:
        return 0.0
    return sum(1 for axis in axes if str(a.get(axis)) != str(b.get(axis))) / len(axes)


def generate(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    axes, total = _axes(spec)
    axis_names = sorted(axes)
    combos = [dict(zip(axis_names, values, strict=False)) for values in
              itertools.product(*[axes[a] for a in axis_names])]
    sampled = False
    if len(combos) > MAX_COMBOS:
        combos = random.Random(_seed(spec)).sample(combos, MAX_COMBOS)
        sampled = True
    corpus = spec.get('corpus') or []
    if not isinstance(corpus, list) or len(corpus) > MAX_ITEMS:
        raise ValueError('corpus must list at most %d existing ideas.' % MAX_ITEMS)
    parsed_corpus = []
    for entry in corpus:
        if not isinstance(entry, dict):
            raise ValueError('Corpus entries must be objects over the axes.')
        parsed_corpus.append(entry)
    weights = spec.get('weights') or {}
    if not isinstance(weights, dict):
        raise ValueError('weights must map axis names to {value: score} objects.')
    parsed_weights = {}
    for axis, table in weights.items():
        if axis not in axes or not isinstance(table, dict):
            raise ValueError('weights must key declared axes to score tables.')
        parsed_weights[axis] = {}
        for value, score in table.items():
            if str(value) not in {str(v) for v in axes[axis]}:
                raise ValueError('weight values must belong to their axis.')
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                raise ValueError('Weight scores must be numbers.')
            parsed_weights[axis][str(value)] = float(score)
    scored = []
    for combo in combos:
        value = sum(parsed_weights.get(axis, {}).get(str(combo[axis]), 0.0)
                    for axis in axis_names)
        novelty = 1.0
        if parsed_corpus:
            novelty = min(_distance(combo, old, axis_names) for old in parsed_corpus)
        scored.append(dict(idea=combo, value=value, novelty=round(novelty, 4)))
    limit = spec.get('limit', 12)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 128:
        raise ValueError('limit must be an integer 1 to 128.')
    # Convergent shortlist first (top half by value), then greedy maximin
    # diversity including distance to the corpus.
    shortlist = sorted(scored, key=lambda item: (-item['value'], str(sorted(item['idea'].items()))))
    shortlist = shortlist[:max(limit * 4, limit)]
    selected = []
    remaining = list(shortlist)
    while remaining and len(selected) < limit:
        best = None
        best_key = None
        for item in remaining:
            diversity = 1.0
            for chosen in selected:
                diversity = min(diversity, _distance(item['idea'], chosen['idea'], axis_names))
            if parsed_corpus:
                diversity = min(diversity, min(_distance(item['idea'], old, axis_names)
                                                for old in parsed_corpus))
            key = (round(diversity, 6), item['value'], item['novelty'])
            if best_key is None or key > best_key or \
                    (key == best_key and str(sorted(item['idea'].items())) < str(sorted(best['idea'].items()))):
                best_key = key
                best = item
        selected.append(best)
        remaining.remove(best)
    return dict(operation='ideation/generate', total_combinations=total,
                evaluated=len(combos), sampled=sampled, ideas=selected)


def blend(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    spaces = {}
    for key in ('first', 'second'):
        raw = spec.get(key)
        if not isinstance(raw, dict) or not 1 <= len(raw) <= MAX_ITEMS:
            raise ValueError('%s must map features to values.' % key)
        spaces[key] = {}
        for name, value in raw.items():
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise ValueError('Feature values must be text or numbers.')
            spaces[key][_text(name, 'feature')] = value
    shared = sorted(set(spaces['first']) & set(spaces['second']))
    clashes = [k for k in shared if str(spaces['first'][k]) != str(spaces['second'][k])]
    blended = dict(spaces['first'])
    for key, value in spaces['second'].items():
        blended.setdefault(key, value)
    return dict(operation='ideation/blend', blended=blended,
                shared_features=shared, clashes=clashes,
                emergent=[k for k in blended if k not in shared],
                note='Space-blending over declared features; clashes are '
                     'reported for the creator to resolve, not auto-resolved.')


def goals(spec):
    """Open-ended goal invention from resources, interests and gaps (254)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    existing = spec.get('existing') or []
    if not isinstance(existing, list) or len(existing) > MAX_ITEMS:
        raise ValueError('existing must list at most %d goals.' % MAX_ITEMS)
    existing_texts = {_text(g, 'goal').lower() for g in existing}
    resources = spec.get('resources') or []
    interests = spec.get('interests') or []
    gaps = spec.get('gaps') or []
    for label, seq in (('resources', resources), ('interests', interests), ('gaps', gaps)):
        if not isinstance(seq, list) or len(seq) > 64:
            raise ValueError('%s must list at most 64 entries.' % label)
    resources = [_text(r, 'resource') for r in resources]
    interests = [_text(i, 'interest') for i in interests]
    gaps = [_text(g, 'gap') for g in gaps]
    candidates = []
    for gap in gaps:
        candidates.append('Close the gap: %s' % gap)
    for interest in interests:
        candidates.append('Explore further: %s' % interest)
    for a, b in itertools.combinations(resources, 2):
        candidates.append('Combine %s with %s' % (a, b))
    novel = [c for c in candidates if c.lower() not in existing_texts]
    limit = spec.get('limit', 12)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 128:
        raise ValueError('limit must be an integer 1 to 128.')
    return dict(operation='ideation/goals', generated=len(candidates),
                novel=novel[:limit],
                note='Template invention over declared inputs; feasibility '
                     'and value are the owner\'s judgement calls.')


def agenda(spec):
    """Curiosity-driven research agenda ordering (255/260)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    topics = spec.get('topics')
    if not isinstance(topics, list) or not 1 <= len(topics) <= MAX_ITEMS:
        raise ValueError('topics must list 1 to %d entries.' % MAX_ITEMS)
    parsed = {}
    for entry in topics:
        if not isinstance(entry, dict) or 'id' not in entry:
            raise ValueError('Each topic needs an id.')
        topic_id = _text(entry['id'], 'topic')
        if topic_id in parsed:
            raise ValueError('Topic ids must be unique.')
        uncertainty = entry.get('uncertainty', 0.5)
        interest = entry.get('interest', 0.5)
        visits = entry.get('visits', 0)
        for label, value in (('uncertainty', uncertainty), ('interest', interest)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not 0.0 <= float(value) <= 1.0:
                raise ValueError('%s must be between 0 and 1.' % label)
        if isinstance(visits, bool) or not isinstance(visits, int) or visits < 0:
            raise ValueError('visits must be a nonnegative integer.')
        depends = entry.get('depends_on') or []
        if not isinstance(depends, list) or len(depends) > 32:
            raise ValueError('depends_on must list at most 32 topic ids.')
        parsed[topic_id] = dict(uncertainty=float(uncertainty), interest=float(interest),
                                visits=visits,
                                depends_on=[_text(d, 'dependency') for d in depends])
    for topic in parsed.values():
        for dep in topic['depends_on']:
            if dep not in parsed:
                raise ValueError('depends_on must name declared topics.')
    total_visits = sum(t['visits'] for t in parsed.values())
    ordered = []
    placed = set()
    remaining = dict(parsed)
    import math as _math
    while remaining:
        best = None
        best_score = None
        for topic_id in sorted(remaining):
            topic = remaining[topic_id]
            unresolved = sum(1 for d in topic['depends_on'] if d not in placed)
            exploration = _math.sqrt(2 * _math.log(max(2, total_visits + 1))
                                     / (topic['visits'] + 1))
            score = (0.5 * topic['uncertainty'] + 0.3 * topic['interest']
                     + 0.2 * min(1.0, exploration))
            score *= 1.0 / (1 + unresolved)
            if best_score is None or score > best_score:
                best_score = score
                best = topic_id
        ordered.append(dict(id=best, score=round(best_score, 6),
                            prerequisites_pending=sum(
                                1 for d in remaining[best]['depends_on'] if d not in placed)))
        placed.add(best)
        del remaining[best]
    return dict(operation='ideation/agenda', agenda=ordered)


def refine(spec):
    """Bounded coordinate hill-climbing over a numeric candidate (258)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    candidate = spec.get('candidate')
    target = spec.get('target')
    if not isinstance(candidate, dict) or not isinstance(target, dict) \
            or not candidate or set(candidate) != set(target) \
            or len(candidate) > 32:
        raise ValueError('candidate and target must share 1 to 32 numeric keys.')
    current = {}
    goal = {}
    for key in candidate:
        for label, raw, store in (('candidate', candidate[key], current),
                                  ('target', target[key], goal)):
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError('%s values must be numbers.' % label)
            store[key] = float(raw)
    weights = spec.get('weights') or {}
    if not isinstance(weights, dict) or any(k not in candidate for k in weights):
        raise ValueError('weights must key candidate names.')
    step = spec.get('step', 0.25)
    if isinstance(step, bool) or not isinstance(step, (int, float)) or not 0 < float(step) <= 10:
        raise ValueError('step must be a positive number up to 10.')
    iterations = spec.get('iterations', 64)
    if isinstance(iterations, bool) or not isinstance(iterations, int) \
            or not 1 <= iterations <= 512:
        raise ValueError('iterations must be an integer 1 to 512.')

    def score(vector):
        return sum(float(weights.get(k, 1.0)) * abs(vector[k] - goal[k]) for k in vector)

    best = dict(current)
    best_score = score(best)
    history = [round(best_score, 6)]
    for _ in range(iterations):
        improved = False
        for key in sorted(best):
            for direction in (1, -1):
                trial = dict(best)
                trial[key] += direction * float(step)
                trial_score = score(trial)
                if trial_score < best_score - 1e-12:
                    best, best_score = trial, trial_score
                    improved = True
        history.append(round(best_score, 6))
        if not improved:
            break
    return dict(operation='ideation/refine', refined=best, score=round(best_score, 6),
                history=history)


def reformulate(spec):
    """Named problem-reformulation operators (item 225)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    problem = spec.get('problem')
    if not isinstance(problem, dict):
        raise ValueError('problem must be an object with representation/goal/constraints.')
    representation = _text(problem.get('representation'), 'representation')
    goal = _text(problem.get('goal'), 'goal')
    constraints = problem.get('constraints') or []
    if not isinstance(constraints, list) or len(constraints) > 64:
        raise ValueError('constraints must list at most 64 entries.')
    constraints = [_text(c, 'constraint') for c in constraints]
    variants = [
        dict(operator='invert', representation=representation,
             goal='Invert the objective: ' + goal, kept_constraints=constraints,
             dropped_constraints=[]),
        dict(operator='dualize', representation='dual of (%s)' % representation,
             goal=goal, kept_constraints=constraints, dropped_constraints=[]),
        dict(operator='change-representation',
             representation='re-express %s in structural/graph terms' % representation,
             goal=goal, kept_constraints=constraints, dropped_constraints=[]),
    ]
    if constraints:
        variants.append(dict(operator='relax-first', representation=representation,
                             goal=goal, kept_constraints=constraints[1:],
                             dropped_constraints=constraints[:1]))
        variants.append(dict(operator='decompose', representation=representation,
                             goal=goal,
                             kept_constraints=constraints,
                             dropped_constraints=[],
                             note='Solve each constraint as a subproblem, then compose.'))
    return dict(operation='ideation/reformulate', problem=problem, variants=variants)


_OPERATIONS = {'generate': generate, 'blend': blend, 'goals': goals,
               'agenda': agenda, 'refine': refine, 'reformulate': reformulate}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'generate')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown ideation operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
