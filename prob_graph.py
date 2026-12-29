"""Bayesian networks: exact inference and BIC structure learning (items 208/209/241).

Discrete variables with declared states; CPTs use the canonical row
order (itertools.product over parent states). Inference enumerates the
joint (bounded to 200k entries), so posteriors, entropies and credible
intervals under the model are exact. Structure learning is greedy
hill-climbing with BIC local scores (max 3 parents), deterministic
tie-breaking, from i.i.d. tabular data supplied in the spec.
"""
import itertools
import math

MAX_VARS = 12
MAX_STATES = 6
MAX_JOINT = 200_000
MAX_ROWS = 5_000
MAX_PARENTS = 3


def _name(value, label='variable'):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('%s names must be short nonempty text.' % label.capitalize())
    return value.strip()


def _states(spec, var):
    states = spec.get('states', {}).get(var)
    if not isinstance(states, list) or not 2 <= len(states) <= MAX_STATES:
        raise ValueError('Each variable needs 2 to %d states.' % MAX_STATES)
    names = [_name(s, 'state') for s in states]
    if len(set(names)) != len(names):
        raise ValueError('State names must be unique per variable.')
    return names


def _prob(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError('Probabilities must be numbers between 0 and 1.')
    return float(value)


def _network(spec):
    variables = spec.get('variables')
    if not isinstance(variables, list) or not 1 <= len(variables) <= MAX_VARS:
        raise ValueError('variables must list 1 to %d names.' % MAX_VARS)
    variables = [_name(v) for v in variables]
    if len(set(variables)) != len(variables):
        raise ValueError('Variable names must be unique.')
    if not isinstance(spec.get('states'), dict):
        raise ValueError('states must map each variable to its state list.')
    states = {v: _states(spec, v) for v in variables}
    joint = 1
    for v in variables:
        joint *= len(states[v])
    if joint > MAX_JOINT:
        raise ValueError('Joint space exceeds %d entries; reduce variables/states.' % MAX_JOINT)
    parents_spec = spec.get('parents') or {}
    cpts_spec = spec.get('cpts') or {}
    if not isinstance(parents_spec, dict) or not isinstance(cpts_spec, dict):
        raise ValueError('parents and cpts must be objects keyed by variable.')
    parents = {}
    cpts = {}
    for var in variables:
        ps = parents_spec.get(var, [])
        if not isinstance(ps, list) or any(p not in variables or p == var for p in ps) \
                or len(set(ps)) != len(ps):
            raise ValueError('Parents of %s must be other declared variables.' % var)
        parents[var] = list(ps)
        combos = list(itertools.product(*[states[p] for p in ps])) if ps else [()]
        rows = cpts_spec.get(var)
        if not isinstance(rows, list) or len(rows) != len(combos):
            raise ValueError('CPT for %s needs %d rows (one per parent combination).'
                             % (var, len(combos)))
        parsed_rows = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(states[var]):
                raise ValueError('CPT rows for %s must give every state of %s.' % (var, var))
            probs = {s: _prob(row[s]) for s in states[var]}
            if abs(sum(probs.values()) - 1.0) > 1e-6:
                raise ValueError('CPT rows for %s must sum to 1.' % var)
            parsed_rows.append(probs)
        cpts[var] = parsed_rows
    # Acyclicity check via repeated leaf stripping.
    remaining = dict(parents)
    progress = True
    while remaining and progress:
        progress = False
        for var in list(remaining):
            if all(p not in remaining for p in remaining[var]):
                del remaining[var]
                progress = True
    if remaining:
        raise ValueError('Parent graph must be acyclic.')
    return variables, states, parents, cpts


def _combo_index(parents_of, states, assignment):
    combo = tuple(assignment[p] for p in parents_of)
    lists = [states[p] for p in parents_of]
    index = 0
    for value, options in zip(combo, lists, strict=False):
        index = index * len(options) + options.index(value)
    return index


def _joint_prob(assignment, variables, states, parents, cpts):
    prob = 1.0
    for var in variables:
        row = cpts[var][_combo_index(parents[var], states, assignment)]
        prob *= row[assignment[var]]
    return prob


def infer(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    variables, states, parents, cpts = _network(spec)
    query = spec.get('query')
    if not isinstance(query, list) or not 1 <= len(query) <= len(variables):
        raise ValueError('query must list 1..%d variables.' % len(variables))
    query = [_name(q) for q in query]
    if any(q not in states or len(set(query)) != len(query) for q in query):
        raise ValueError('query entries must be distinct declared variables.')
    evidence = spec.get('evidence') or {}
    if not isinstance(evidence, dict):
        raise ValueError('evidence must map variables to observed states.')
    for var, value in evidence.items():
        if var not in states or value not in states[var]:
            raise ValueError('Evidence must name a variable and one of its states.')
    marginal = {}
    total = 0.0
    for combo in itertools.product(*[states[v] for v in variables]):
        assignment = dict(zip(variables, combo, strict=False))
        if any(assignment[v] != s for v, s in evidence.items()):
            continue
        weight = _joint_prob(assignment, variables, states, parents, cpts)
        total += weight
        key = tuple(assignment[q] for q in query)
        marginal[key] = marginal.get(key, 0.0) + weight
    if total <= 0:
        raise ValueError('Evidence has probability zero under this network.')
    posterior = {}
    entropy = 0.0
    for key in sorted(marginal):
        p = marginal[key] / total
        posterior['='.join(key)] = round(p, 10)
        if p > 0:
            entropy -= p * math.log2(p)
    result = dict(operation='prob/infer', posterior=posterior,
                  evidence_probability=round(total, 10),
                  entropy_bits=round(entropy, 6))
    if len(query) == 1:
        var = query[0]
        cumulative = 0.0
        interval = {}
        ordered = [(s, marginal.get((s,), 0.0) / total) for s in states[var]]
        for state, p in ordered:
            cumulative += p
            interval[state] = round(cumulative, 10)
        result['cumulative'] = interval
    return result


def _local_bic(var, parents_of, data, states, n_rows):
    counts = {}
    parent_counts = {}
    for row in data:
        key = tuple(row[p] for p in parents_of)
        parent_counts[key] = parent_counts.get(key, 0) + 1
        bucket = counts.setdefault(key, {})
        bucket[row[var]] = bucket.get(row[var], 0) + 1
    loglik = 0.0
    for key, bucket in counts.items():
        for value, count in bucket.items():
            if count:
                loglik += count * math.log(count / parent_counts[key])
    combos = 1
    for p in parents_of:
        combos *= len(states[p])
    params = combos * (len(states[var]) - 1)
    return loglik - 0.5 * params * math.log(max(2, n_rows))


def _acyclic(parents, variables):
    remaining = {v: list(parents[v]) for v in variables}
    progress = True
    while remaining and progress:
        progress = False
        for var in list(remaining):
            if all(p not in remaining for p in remaining[var]):
                del remaining[var]
                progress = True
    return not remaining


def learn(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    variables = spec.get('variables')
    if not isinstance(variables, list) or not 1 <= len(variables) <= 8:
        raise ValueError('learn supports 1 to 8 variables.')
    variables = [_name(v) for v in variables]
    if len(set(variables)) != len(variables):
        raise ValueError('Variable names must be unique.')
    if not isinstance(spec.get('states'), dict):
        raise ValueError('states must map each variable to its state list.')
    states = {v: _states(spec, v) for v in variables}
    data = spec.get('data')
    if not isinstance(data, list) or not 2 <= len(data) <= MAX_ROWS:
        raise ValueError('data must contain 2 to %d rows.' % MAX_ROWS)
    rows = []
    for row in data:
        if not isinstance(row, dict):
            raise ValueError('Each data row must be an object.')
        parsed = {}
        for var in variables:
            if row.get(var) not in states[var]:
                raise ValueError('Rows must give every variable one of its states.')
            parsed[var] = row[var]
        rows.append(parsed)
    parents = {v: [] for v in variables}
    scores = {v: _local_bic(v, [], rows, states, len(rows)) for v in variables}
    improved = True
    while improved:
        improved = False
        best = None
        for child in variables:
            for parent in variables:
                if parent == child or parent in parents[child] \
                        or len(parents[child]) >= MAX_PARENTS:
                    continue
                trial = parents[child] + [parent]
                trial_map = dict(parents)
                trial_map[child] = trial
                if not _acyclic(trial_map, variables):
                    continue
                gain = _local_bic(child, trial, rows, states, len(rows)) - scores[child]
                if gain > 1e-9 and (best is None or gain > best[0]
                                    or (gain == best[0] and (parent, child) < (best[1], best[2]))):
                    best = (gain, parent, child)
        if best is not None:
            _gain, parent, child = best
            parents[child].append(parent)
            scores[child] = _local_bic(child, parents[child], rows, states, len(rows))
            improved = True
    return dict(operation='prob/learn', parents={v: sorted(parents[v]) for v in variables},
                bic=round(sum(scores.values()), 4), rows=len(rows),
                note='Greedy BIC hill-climbing (max %d parents); equivalence-class '
                     'ambiguity is not resolved.' % MAX_PARENTS)


_OPERATIONS = {'infer': infer, 'learn': learn}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'infer')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown probability operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
