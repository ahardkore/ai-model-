"""Multi-hop causal reasoning, counterfactuals, abduction (items 201/202/218/231/293).

Present-scope linear structural causal models: each variable is a bounded
linear combination of its parents plus an exogenous term. Supports
multi-hop effect propagation, Pearl's abduction-action-prediction
counterfactuals (same exogenous noise, intervened system), backdoor
adjustment-set checking via ancestral moral-graph d-separation, and
minimal-shock abductive explanations of observations. Deterministic,
no learning from data (structure and coefficients are supplied).
"""
import math

MAX_NODES = 64
MAX_EDGES = 512
MAX_VALUE = 1e6


def _name(value, label='node'):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('%s names must be short nonempty text.' % label.capitalize())
    return value.strip()


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or abs(value) > MAX_VALUE:
        raise ValueError('%s must be a finite number within bounds.' % label)
    return float(value)


def _graph(spec):
    nodes = spec.get('nodes')
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
        raise ValueError('nodes must be a list of 1 to %d names.' % MAX_NODES)
    names = [_name(n) for n in nodes]
    if len(set(names)) != len(names):
        raise ValueError('Node names must be unique.')
    parents = {name: [] for name in names}          # name -> [(parent, weight)]
    children = {name: [] for name in names}
    edges = spec.get('edges') or []
    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        raise ValueError('edges must be a list of at most %d entries.' % MAX_EDGES)
    seen = set()
    for edge in edges:
        if isinstance(edge, (list, tuple)) and len(edge) == 2:
            source, target, weight = edge[0], edge[1], 1.0
        elif isinstance(edge, dict) and 'from' in edge and 'to' in edge:
            source, target = edge['from'], edge['to']
            weight = _number(edge.get('weight', 1.0), 'edge weight')
        else:
            raise ValueError('Edges must be [from, to] pairs or {from, to, weight} objects.')
        source, target = _name(source), _name(target)
        if source not in parents or target not in parents:
            raise ValueError('Edge endpoints must be declared nodes.')
        if source == target or (source, target) in seen:
            raise ValueError('Edges must not be self-loops or duplicates.')
        seen.add((source, target))
        parents[target].append((source, weight))
        children[source].append(target)
    # Topological order (Kahn); a cycle means the spec is not a DAG.
    indegree = {name: len(parents[name]) for name in names}
    ready = sorted(n for n in names if indegree[n] == 0)
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for child in children[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
        ready.sort()
    if len(order) != len(names):
        raise ValueError('Causal graph must be acyclic.')
    return names, parents, order


def _values(spec, key='interventions'):
    raw = spec.get(key) or {}
    if not isinstance(raw, dict) or len(raw) > MAX_NODES:
        raise ValueError('%s must be an object of node values.' % key)
    return {_name(k): _number(v, 'value for %s' % k) for k, v in raw.items()}


def _solve(names, parents, order, exogenous, interventions):
    values = {}
    for node in order:
        if node in interventions:
            values[node] = interventions[node]
        else:
            total = exogenous.get(node, 0.0)
            for parent, weight in parents[node]:
                total += weight * values[parent]
            values[node] = total
    return values


def effects(spec):
    """Propagate interventions through the graph (multi-hop)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, parents, order = _graph(spec)
    interventions = _values(spec)
    exogenous = _values(spec, 'exogenous')
    known = set(names)
    for node in list(interventions) + list(exogenous):
        if node not in known:
            raise ValueError('Unknown node: %s' % node)
    values = _solve(names, parents, order, exogenous, interventions)
    baseline = _solve(names, parents, order, exogenous, {})
    changed = {n: round(values[n] - baseline[n], 10) for n in names
               if abs(values[n] - baseline[n]) > 1e-12}
    return dict(operation='causal/effects', values={n: round(values[n], 10) for n in names},
                changed=changed, topo_order=order)


def counterfactual(spec):
    """Abduction-action-prediction: same exogenous noise, intervened system."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, parents, order = _graph(spec)
    observed = _values(spec, 'observed')
    interventions = _values(spec, 'interventions')
    known = set(names)
    for node in list(observed) + list(interventions):
        if node not in known:
            raise ValueError('Unknown node: %s' % node)
    noise = {}
    for node in order:
        base = sum(weight * observed.get(parent, 0.0) for parent, weight in parents[node])
        noise[node] = observed.get(node, 0.0) - base if node in observed else 0.0
    # Nodes the observation did not pin keep zero noise; intervened nodes
    # keep their factual noise in the store but are overridden in action.
    cf = _solve(names, parents, order, noise, interventions)
    factual = _solve(names, parents, order, noise, {})
    return dict(operation='causal/counterfactual',
                counterfactual={n: round(cf[n], 10) for n in names},
                factual={n: round(factual[n], 10) for n in names},
                exogenous=noise,
                difference={n: round(cf[n] - factual[n], 10) for n in names
                            if abs(cf[n] - factual[n]) > 1e-12})


def _d_connected(parents, order, x, y, given):
    """Path-based d-separation via ancestral moral graph (bounded graphs)."""
    relevant = set()
    stack = [x, y] + list(given)
    while stack:
        node = stack.pop()
        if node in relevant:
            continue
        relevant.add(node)
        stack.extend(p for p, _w in parents[node])
    adjacency = {n: set() for n in relevant}
    for node in relevant:
        ps = [p for p, _w in parents[node] if p in relevant]
        for p in ps:
            adjacency[node].add(p)
            adjacency[p].add(node)
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                adjacency[ps[i]].add(ps[j])
                adjacency[ps[j]].add(ps[i])
    blocked = set(given) - {x, y}
    seen = {x}
    frontier = [x]
    while frontier:
        current = frontier.pop()
        if current == y:
            return True
        for nxt in adjacency[current]:
            if nxt not in seen and nxt not in blocked:
                seen.add(nxt)
                frontier.append(nxt)
    return y in seen


def backdoor(spec):
    """Check whether a set satisfies the backdoor criterion for X -> Y."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, parents, order = _graph(spec)
    treatment = _name(spec.get('treatment'), 'treatment')
    outcome = _name(spec.get('outcome'), 'outcome')
    known = set(names)
    if treatment not in known or outcome not in known or treatment == outcome:
        raise ValueError('Treatment and outcome must be distinct declared nodes.')
    # Descendants of treatment (must never be conditioned on).
    children = {}
    for node, ps in parents.items():
        for p, _w in ps:
            children.setdefault(p, []).append(node)
    descendants = set()
    frontier = list(children.get(treatment, []))
    while frontier:
        node = frontier.pop()
        if node not in descendants:
            descendants.add(node)
            frontier.extend(children.get(node, []))
    given = spec.get('adjust')
    if given is None:
        given = [p for p, _w in parents[treatment]]
    if not isinstance(given, list) or len(given) > MAX_NODES:
        raise ValueError('adjust must be a list of node names.')
    given = [_name(g) for g in given]
    if any(g not in known for g in given) or len(set(given)) != len(given):
        raise ValueError('adjust entries must be distinct declared nodes.')
    problems = []
    if treatment in given or outcome in given:
        problems.append('adjustment set must not contain treatment or outcome')
    if set(given) & descendants:
        problems.append('adjustment set contains a descendant of treatment')
    # Backdoor paths: d-connection in the graph with treatment->children
    # arrows removed; given must block every such path.
    mutilated = {n: list(ps) for n, ps in parents.items()}
    for child in children.get(treatment, []):
        mutilated[child] = [(p, w) for p, w in mutilated[child] if p != treatment]
    if not problems and _d_connected(mutilated, order, treatment, outcome, set(given)):
        problems.append('a backdoor path between treatment and outcome remains open')
    return dict(operation='causal/backdoor', treatment=treatment, outcome=outcome,
                adjust=sorted(given), valid=not problems, problems=problems)


def abduce(spec):
    """Minimal exogenous shocks explaining the observed values exactly."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, parents, order = _graph(spec)
    observed = _values(spec, 'observed')
    if any(n not in set(names) for n in observed):
        raise ValueError('Observed nodes must be declared nodes.')
    shocks = {}
    explained = {}
    for node in order:
        predicted = sum(w * explained[p] for p, w in parents[node])
        if node in observed:
            shocks[node] = round(observed[node] - predicted, 10)
            explained[node] = observed[node]
        else:
            explained[node] = predicted
    reproduced = all(abs(explained[n] - observed[n]) < 1e-9 for n in observed)
    nonzero = {n: v for n, v in shocks.items() if abs(v) > 1e-12}
    return dict(operation='causal/abduce', shocks=nonzero, explained=reproduced,
                values={n: round(explained[n], 10) for n in names})


_OPERATIONS = {'effects': effects, 'counterfactual': counterfactual,
               'backdoor': backdoor, 'abduce': abduce}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'effects')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown causal operation: %r (use one of %s).'
                         % (operation, ', '.join(sorted(_OPERATIONS))))
    return _OPERATIONS[operation](spec)
