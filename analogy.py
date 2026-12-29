"""Structure mapping, transfer and metaphor mapping (items 203/240/243/259).

A bounded similarity-flooding structure mapper in the spirit of SME:
entities start with attribute-overlap scores, scores propagate through
matched relations for a few rounds, then a greedy one-to-one assignment
picks the mapping. Reports preserved relations, projected inferences
(source relations whose image is absent in the target — the classic
analogical inference), and a 0..1 mapping quality score. The same
engine ranks metaphor mappings between concept attribute sets.
"""
MAX_ENTITIES = 48
MAX_RELATIONS = 512
MAX_ROUNDS = 6


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _structure(spec, key):
    raw = spec.get(key)
    if not isinstance(raw, dict):
        raise ValueError('%s must be an object with entities and relations.' % key)
    entities = raw.get('entities')
    if not isinstance(entities, list) or not 1 <= len(entities) <= MAX_ENTITIES:
        raise ValueError('%s.entities must list 1 to %d names.' % (key, MAX_ENTITIES))
    names = [_text(e, 'entity') for e in entities]
    if len(set(names)) != len(names):
        raise ValueError('%s entity names must be unique.' % key)
    known = set(names)
    attributes = {}
    raw_attributes = raw.get('attributes') or {}
    if not isinstance(raw_attributes, dict):
        raise ValueError('%s.attributes must map entity names to value lists.' % key)
    for entity, values in raw_attributes.items():
        entity = _text(entity, 'attribute entity')
        if entity not in known or not isinstance(values, list) or len(values) > 32:
            raise ValueError('attributes must be value lists for declared entities.')
        attributes[entity] = {_text(v, 'attribute value') for v in values}
    relations = []
    raw_relations = raw.get('relations') or []
    if not isinstance(raw_relations, list) or len(raw_relations) > MAX_RELATIONS:
        raise ValueError('%s.relations must list at most %d triples.' % (key, MAX_RELATIONS))
    for rel in raw_relations:
        if not (isinstance(rel, (list, tuple)) and len(rel) == 3):
            raise ValueError('Relations must be [head, relation, tail] triples.')
        head, name, tail = (_text(rel[0], 'relation head'), _text(rel[1], 'relation name'),
                            _text(rel[2], 'relation tail'))
        if head not in known or tail not in known:
            raise ValueError('Relation endpoints must be declared entities.')
        relations.append((head, name, tail))
    return names, attributes, relations


def _jaccard(a, b):
    if not a and not b:
        return 0.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _map(source, target):
    s_names, s_attrs, s_rels = source
    t_names, t_attrs, t_rels = target
    scores = {}
    for s in s_names:
        for t in t_names:
            scores[(s, t)] = _jaccard(s_attrs.get(s, set()), t_attrs.get(t, set()))
    s_by_rel = {}
    for head, name, tail in s_rels:
        s_by_rel.setdefault(name, []).append((head, tail))
    t_by_rel = {}
    for head, name, tail in t_rels:
        t_by_rel.setdefault(name, []).append((head, tail))
    for _round in range(MAX_ROUNDS):
        updated = dict(scores)
        for name, s_pairs in s_by_rel.items():
            t_pairs = t_by_rel.get(name, [])
            if not t_pairs:
                continue
            for s_head, s_tail in s_pairs:
                for t_head, t_tail in t_pairs:
                    boost = (scores.get((s_head, t_head), 0.0)
                             + scores.get((s_tail, t_tail), 0.0)) / 2.0
                    for pair, value in (((s_head, t_head), boost), ((s_tail, t_tail), boost)):
                        updated[pair] = max(updated[pair], 0.5 * updated[pair] + 0.5 * value)
        scores = updated
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    mapping = {}
    used_t = set()
    for (s, t), score in ranked:
        if score <= 0 or s in mapping or t in used_t:
            continue
        mapping[s] = t
        used_t.add(t)
    preserved = [[h, n, tl] for h, n, tl in s_rels
                 if h in mapping and tl in mapping and (mapping[h], n, mapping[tl]) in t_rels]
    projected = [[mapping[h], n, mapping[tl]] for h, n, tl in s_rels
                 if h in mapping and tl in mapping and (mapping[h], n, mapping[tl]) not in t_rels]
    matched = len(preserved)
    total = max(1, len(s_rels))
    precision = matched / max(1, sum(1 for h, _n, tl in s_rels if h in mapping and tl in mapping))
    quality = round(2 * precision * (matched / total) / (precision + matched / total), 4) \
        if matched else 0.0
    return dict(mapping=mapping,
                scores={s: round(scores[(s, t)], 4) for s, t in sorted(mapping.items())},
                preserved_relations=preserved, projected_inferences=projected,
                quality=quality, coverage=round(len(mapping) / max(1, len(s_names)), 4))


def map_structures(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    source = _structure(spec, 'source')
    target = _structure(spec, 'target')
    result = _map(source, target)
    result['operation'] = 'analogy/map'
    return result


def metaphor(spec):
    """Rank conventional-metaphor style mappings from attribute overlap."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    concepts = spec.get('concepts')
    if not isinstance(concepts, dict) or not 2 <= len(concepts) <= 32:
        raise ValueError('concepts must map 2 to 32 concept names to attribute lists.')
    parsed = {}
    for name, values in concepts.items():
        name = _text(name, 'concept')
        if not isinstance(values, list) or len(values) > 32:
            raise ValueError('Each concept needs an attribute list of at most 32 values.')
        parsed[name] = {_text(v, 'attribute') for v in values}
    names = sorted(parsed)
    ranked = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            score = _jaccard(parsed[a], parsed[b])
            if score > 0:
                ranked.append(dict(concepts=[a, b], shared=sorted(parsed[a] & parsed[b]),
                                   score=round(score, 4)))
    ranked.sort(key=lambda item: (-item['score'], item['concepts']))
    return dict(operation='analogy/metaphor', mappings=ranked[:64],
                note='Ranked by shared attributes; direction (vehicle/tenor) is '
                     'interpretive and deliberately not asserted.')


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'map')
    if operation == 'map':
        return map_structures(spec)
    if operation == 'metaphor':
        return metaphor(spec)
    raise ValueError('Unknown analogy operation: %r.' % (operation,))
