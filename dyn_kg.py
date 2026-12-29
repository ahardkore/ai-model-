"""Dynamic knowledge graph with evolving schema (items 226/227/235/238).

A stateless temporal knowledge-graph engine: the caller supplies the
graph plus operations in each spec, and gets back the updated graph,
schema violations, and functional-relation contradictions. Supports
time-scoped neighbourhood queries, is-a taxonomy operations
(ancestors/descendants/LCA), and explicit co-occurrence embeddings
(context vectors from relation adjacency, cosine similarity).
"""
import math

MAX_NODES = 512
MAX_EDGES = 4096
MAX_OPS = 256
MAX_TIME = 10 ** 9


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _time(value, label):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or abs(value) > MAX_TIME:
        raise ValueError('%s must be a finite time within bounds.' % label)
    return float(value)


def _graph(spec):
    nodes = {}
    raw_nodes = spec.get('nodes') or []
    if not isinstance(raw_nodes, list) or len(raw_nodes) > MAX_NODES:
        raise ValueError('nodes must list at most %d entries.' % MAX_NODES)
    for entry in raw_nodes:
        if isinstance(entry, str):
            entry = {'id': entry}
        if not isinstance(entry, dict) or 'id' not in entry:
            raise ValueError('Each node needs an id and optional type.')
        node_id = _text(entry['id'], 'node id')
        if node_id in nodes:
            raise ValueError('Duplicate node id: %s' % node_id)
        nodes[node_id] = dict(id=node_id, type=_text(entry.get('type') or 'thing', 'node type'))
    edges = []
    raw_edges = spec.get('edges') or []
    if not isinstance(raw_edges, list) or len(raw_edges) > MAX_EDGES:
        raise ValueError('edges must list at most %d entries.' % MAX_EDGES)
    for entry in raw_edges:
        if not isinstance(entry, dict) or not all(k in entry for k in ('from', 'to', 'rel')):
            raise ValueError('Each edge needs from/to/rel.')
        edges.append(_edge(entry, nodes))
    schema = spec.get('schema') or {}
    if not isinstance(schema, dict):
        raise ValueError('schema must be an object.')
    relations = schema.get('relations') or {}
    if not isinstance(relations, dict) or len(relations) > 256:
        raise ValueError('schema.relations must map at most 256 relation names.')
    parsed_schema = {}
    for rel, rules in relations.items():
        rel = _text(rel, 'relation')
        if not isinstance(rules, dict):
            raise ValueError('Schema rules for %s must be an object.' % rel)
        parsed_schema[rel] = dict(
            from_types=[_text(t, 'from type') for t in rules.get('from_types') or []],
            to_types=[_text(t, 'to type') for t in rules.get('to_types') or []],
            functional=bool(rules.get('functional')))
    return nodes, edges, parsed_schema


def _edge(entry, nodes=None):
    source, target, rel = _text(entry['from'], 'edge from'), _text(entry['to'], 'edge to'), \
        _text(entry['rel'], 'edge relation')
    if nodes is not None and (source not in nodes or target not in nodes):
        raise ValueError('Edge endpoints must be declared nodes.')
    valid_from = _time(entry.get('valid_from'), 'valid_from')
    valid_to = _time(entry.get('valid_to'), 'valid_to')
    if valid_from is not None and valid_to is not None and valid_to <= valid_from:
        raise ValueError('valid_to must be after valid_from.')
    return dict(**{'from': source, 'to': target, 'rel': rel,
                   'valid_from': valid_from, 'valid_to': valid_to})


def _active(edge, at):
    if at is None:
        return edge['valid_to'] is None
    if edge['valid_from'] is not None and at < edge['valid_from']:
        return False
    if edge['valid_to'] is not None and at >= edge['valid_to']:
        return False
    return True


def _violations(nodes, edges, schema, rejected):
    problems = list(rejected)
    for edge in edges:
        rules = schema.get(edge['rel'])
        if rules:
            if rules['from_types'] and nodes[edge['from']]['type'] not in rules['from_types']:
                problems.append('edge %s -%s-> %s: subject type %s not allowed'
                                % (edge['from'], edge['rel'], edge['to'],
                                   nodes[edge['from']]['type']))
            if rules['to_types'] and nodes[edge['to']]['type'] not in rules['to_types']:
                problems.append('edge %s -%s-> %s: object type %s not allowed'
                                % (edge['from'], edge['rel'], edge['to'],
                                   nodes[edge['to']]['type']))
    # Functional relations: one active object per subject at any time.
    for rel, rules in schema.items():
        if not rules['functional']:
            continue
        by_subject = {}
        for edge in edges:
            if edge['rel'] != rel:
                continue
            by_subject.setdefault(edge['from'], []).append(edge)
        for subject, group in by_subject.items():
            overlaps = []
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    a, b = group[i], group[j]
                    a_end = a['valid_to'] if a['valid_to'] is not None else float('inf')
                    b_end = b['valid_to'] if b['valid_to'] is not None else float('inf')
                    a_start = a['valid_from'] if a['valid_from'] is not None else float('-inf')
                    b_start = b['valid_from'] if b['valid_from'] is not None else float('-inf')
                    if max(a_start, b_start) < min(a_end, b_end):
                        overlaps.append((a['to'], b['to']))
            if overlaps:
                problems.append('functional relation %s for %s has overlapping values %s'
                                % (rel, subject, overlaps[:4]))
    return problems


def apply_ops(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    nodes, edges, schema = _graph(spec)
    rejected = []
    operations = spec.get('operations') or []
    if not isinstance(operations, list) or len(operations) > MAX_OPS:
        raise ValueError('operations must list at most %d entries.' % MAX_OPS)
    for op in operations:
        if not isinstance(op, dict) or 'op' not in op:
            raise ValueError('Each operation needs an op field.')
        kind = op['op']
        if kind == 'add_node':
            node_id = _text(op.get('id'), 'node id')
            if node_id in nodes:
                rejected.append('add_node %s: already exists' % node_id)
                continue
            if len(nodes) >= MAX_NODES:
                rejected.append('add_node %s: node limit reached' % node_id)
                continue
            nodes[node_id] = dict(id=node_id,
                                  type=_text(op.get('type') or 'thing', 'node type'))
        elif kind == 'add_edge':
            edge = _edge(op, nodes)
            if len(edges) >= MAX_EDGES:
                rejected.append('add_edge: edge limit reached')
                continue
            edges.append(edge)
        elif kind == 'retract_edge':
            probe = _edge(op, nodes)
            at = _time(op.get('at'), 'retraction time')
            matched = [e for e in edges if e['from'] == probe['from']
                       and e['to'] == probe['to'] and e['rel'] == probe['rel']]
            if not matched:
                rejected.append('retract_edge: no matching edge')
                continue
            for edge in matched:
                if edge['valid_to'] is None:
                    edge['valid_to'] = at
        elif kind == 'add_relation_rule':
            rel = _text(op.get('rel'), 'relation')
            schema[rel] = dict(
                from_types=[_text(t, 'from type') for t in op.get('from_types') or []],
                to_types=[_text(t, 'to type') for t in op.get('to_types') or []],
                functional=bool(op.get('functional')))
        else:
            raise ValueError('Unknown graph operation: %r.' % (kind,))
    return dict(operation='kg/apply',
                nodes=sorted(nodes.values(), key=lambda n: n['id']),
                edges=edges,
                violations=_violations(nodes, edges, schema, rejected),
                schema=dict(relations=schema))


def taxonomy(spec):
    """Ancestors/descendants/LCA over is-a edges (item 238)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    nodes, edges, _schema = _graph(spec)
    # parents[child] = direct superclasses.
    direct = {}
    for edge in edges:
        if edge['rel'] in ('is-a', 'subclass-of', 'isa'):
            direct.setdefault(edge['from'], set()).add(edge['to'])

    def ancestors(node):
        seen = set()
        stack = list(direct.get(node, ()))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(direct.get(current, ()))
        return seen

    def descendants(node):
        children = {}
        for child, supers in direct.items():
            for sup in supers:
                children.setdefault(sup, set()).add(child)
        seen = set()
        stack = list(children.get(node, ()))
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(children.get(current, ()))
        return seen

    node = _text(spec.get('node'), 'node')
    if node not in nodes:
        raise ValueError('node must be declared.')
    result = dict(operation='kg/taxonomy', node=node,
                  ancestors=sorted(ancestors(node)),
                  descendants=sorted(descendants(node))[:MAX_NODES])
    other = spec.get('other')
    if other is not None:
        other = _text(other, 'other')
        if other not in nodes:
            raise ValueError('other must be declared.')
        common = ancestors(node) & ancestors(other)
        # Lowest common ancestors: common ancestors that are not ancestors
        # of any other common ancestor.
        lowest = [c for c in common
                  if not any(c != o and c in ancestors(o) for o in common)]
        result['lowest_common_ancestors'] = sorted(lowest)
        result['other'] = other
    return result


def query(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    nodes, edges, _schema = _graph(spec)
    at = _time(spec.get('at'), 'at')
    seed = _text(spec.get('node'), 'node')
    if seed not in nodes:
        raise ValueError('node must be declared.')
    hops = spec.get('hops', 1)
    if isinstance(hops, bool) or not isinstance(hops, int) or not 0 <= hops <= 4:
        raise ValueError('hops must be an integer 0 to 4.')
    adjacency = {}
    for edge in edges:
        if _active(edge, at):
            adjacency.setdefault(edge['from'], []).append(edge)
            adjacency.setdefault(edge['to'], []).append(
                dict(**{'from': edge['to'], 'to': edge['from'], 'rel': edge['rel'],
                        'valid_from': edge['valid_from'], 'valid_to': edge['valid_to']}))
    reached = {seed: 0}
    frontier = [seed]
    for hop in range(1, hops + 1):
        nxt = []
        for node in frontier:
            for edge in adjacency.get(node, []):
                if edge['to'] not in reached:
                    reached[edge['to']] = hop
                    nxt.append(edge['to'])
        frontier = nxt
    active_edges = [e for e in edges if _active(e, at)
                    and e['from'] in reached and e['to'] in reached]
    return dict(operation='kg/query', node=seed, at=at,
                reached=sorted(reached.items(), key=lambda kv: kv[1]),
                edges=active_edges)


def embed(spec):
    """Co-occurrence context embeddings with cosine neighbours (item 235)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    nodes, edges, _schema = _graph(spec)
    vectors = {n: {} for n in nodes}
    for edge in edges:
        for node, other in ((edge['from'], edge['to']), (edge['to'], edge['from'])):
            key = edge['rel'] + ':' + other
            vectors[node][key] = vectors[node].get(key, 0) + 1
            vectors[node]['rel:' + edge['rel']] = vectors[node].get('rel:' + edge['rel'], 0) + 1

    def cosine(a, b):
        va, vb = vectors[a], vectors[b]
        if not va or not vb:
            return 0.0
        dot = sum(va[k] * vb.get(k, 0) for k in va)
        na = math.sqrt(sum(v * v for v in va.values()))
        nb = math.sqrt(sum(v * v for v in vb.values()))
        return dot / (na * nb) if na and nb else 0.0

    target = spec.get('node')
    result = dict(operation='kg/embed', dimensions=max((len(v) for v in vectors.values()),
                                                       default=0))
    if target is not None:
        target = _text(target, 'node')
        if target not in nodes:
            raise ValueError('node must be declared.')
        neighbours = sorted(((cosine(target, other), other) for other in nodes
                             if other != target), reverse=True)[:16]
        result['node'] = target
        result['neighbours'] = [dict(node=n, cosine=round(s, 6))
                                for s, n in neighbours if s > 0]
    return result


_OPERATIONS = {'apply': apply_ops, 'taxonomy': taxonomy, 'query': query, 'embed': embed}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'apply')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown knowledge-graph operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
