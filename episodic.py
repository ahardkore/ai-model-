"""Episodic memory: retrieval, recombination, consolidation, narrative (215/223/237).

Episodes are structured records (numeric/categorical features plus an
event-token sequence). Retrieval ranks by feature cosine blended with
sequence overlap; recombination splices two episodes at a shared
anchor (or midpoint) with averaged features — reconstruction, not
playback; consolidation generalizes a set of episodes into a schema of
feature statistics and common tokens. Narrative analysis extracts
protagonist/goal/obstacle/resolution roles from structured events
with transparent rules.
"""
import math

MAX_EPISODES = 512
MAX_FEATURES = 64
MAX_TOKENS = 512
MAX_EVENTS = 512


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _episode(raw):
    if not isinstance(raw, dict) or 'id' not in raw:
        raise ValueError('Episodes need an id.')
    episode_id = _text(raw['id'], 'episode id')
    features = raw.get('features') or {}
    if not isinstance(features, dict) or len(features) > MAX_FEATURES:
        raise ValueError('features must map at most %d names to values.' % MAX_FEATURES)
    parsed_features = {}
    for key, value in features.items():
        key = _text(key, 'feature')
        if isinstance(value, bool) or not isinstance(value, (int, float, str)) \
                or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError('Feature values must be finite numbers or text.')
        parsed_features[key] = value
    sequence = raw.get('sequence') or []
    if not isinstance(sequence, list) or len(sequence) > MAX_TOKENS:
        raise ValueError('sequence must list at most %d tokens.' % MAX_TOKENS)
    tokens = [_text(t, 'sequence token') for t in sequence]
    return dict(id=episode_id, features=parsed_features, sequence=tokens)


def _episodes(spec):
    raw = spec.get('episodes')
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_EPISODES:
        raise ValueError('episodes must list 1 to %d entries.' % MAX_EPISODES)
    parsed = [_episode(e) for e in raw]
    if len({e['id'] for e in parsed}) != len(parsed):
        raise ValueError('Episode ids must be unique.')
    return parsed


def _numeric_vector(episode, keys):
    vector = []
    for key in keys:
        value = episode['features'].get(key)
        vector.append(float(value) if isinstance(value, (int, float)) else 0.0)
    return vector


def _similarity(a, b):
    keys = sorted(set(a['features']) | set(b['features']))
    numeric = [k for k in keys if isinstance(a['features'].get(k), (int, float))
               or isinstance(b['features'].get(k), (int, float))]
    va = _numeric_vector(a, numeric)
    vb = _numeric_vector(b, numeric)
    dot = sum(x * y for x, y in zip(va, vb, strict=False))
    na = math.sqrt(sum(x * x for x in va))
    nb = math.sqrt(sum(y * y for y in vb))
    cosine = dot / (na * nb) if na and nb else 0.0
    sa, sb = set(a['sequence']), set(b['sequence'])
    overlap = len(sa & sb) / len(sa | sb) if (sa or sb) else 0.0
    shared_text = 0
    for key in keys:
        if key in a['features'] and str(a['features'][key]) == str(b['features'].get(key)):
            shared_text += 1
    text_score = shared_text / max(1, len(keys))
    return round(0.6 * cosine + 0.25 * overlap + 0.15 * text_score, 6)


def retrieve(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    episodes = _episodes(spec)
    cue = _episode(spec.get('cue') or {})
    limit = spec.get('limit', 5)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 64:
        raise ValueError('limit must be an integer 1 to 64.')
    scored = sorted((( _similarity(cue, e), e['id']) for e in episodes),
                    key=lambda item: (-item[0], item[1]))
    return dict(operation='episodic/retrieve',
                hits=[dict(id=eid, similarity=score) for score, eid in scored[:limit]
                      if score > 0])


def recombine(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    episodes = {e['id']: e for e in _episodes(spec)}
    first_id = _text(spec.get('first'), 'first episode')
    second_id = _text(spec.get('second'), 'second episode')
    if first_id not in episodes or second_id not in episodes:
        raise ValueError('first/second must name declared episodes.')
    a, b = episodes[first_id], episodes[second_id]
    anchor = None
    b_tokens = set(b['sequence'])
    for token in a['sequence']:
        if token in b_tokens:
            anchor = token
            break
    if anchor is not None:
        cut_a = a['sequence'].index(anchor)
        cut_b = b['sequence'].index(anchor)
        spliced = a['sequence'][:cut_a] + b['sequence'][cut_b:]
        method = 'anchor:%s' % anchor
    else:
        spliced = a['sequence'][:len(a['sequence']) // 2] + \
            b['sequence'][len(b['sequence']) // 2:]
        method = 'midpoint'
    features = {}
    for key in sorted(set(a['features']) | set(b['features'])):
        va, vb = a['features'].get(key), b['features'].get(key)
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            features[key] = round((float(va) + float(vb)) / 2, 6)
        elif key in a['features']:
            features[key] = va
        else:
            features[key] = vb
    return dict(operation='episodic/recombine',
                episode=dict(id='blend:%s+%s' % (first_id, second_id),
                             features=features, sequence=spliced[:MAX_TOKENS]),
                method=method, lineage=[first_id, second_id],
                note='Reconstruction: averaged features and spliced sequence '
                     'are a blend, not a retrieved memory.')


def consolidate(spec):
    """Generalize episodes into a schema: stats + common tokens (item 223)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    episodes = _episodes(spec)
    keys = sorted({k for e in episodes for k in e['features']})
    schema_features = {}
    for key in keys:
        values = [float(e['features'][key]) for e in episodes
                  if isinstance(e['features'].get(key), (int, float))]
        if values:
            mean = sum(values) / len(values)
            variance = sum((v - mean) ** 2 for v in values) / len(values)
            schema_features[key] = dict(kind='numeric', count=len(values),
                                        mean=round(mean, 6),
                                        std=round(math.sqrt(variance), 6))
        else:
            tally = {}
            for e in episodes:
                if key in e['features']:
                    tally[str(e['features'][key])] = tally.get(str(e['features'][key]), 0) + 1
            schema_features[key] = dict(kind='categorical', count=sum(tally.values()),
                                        mode=max(sorted(tally.items()),
                                                 key=lambda kv: kv[1])[0] if tally else None)
    common = set(episodes[0]['sequence'])
    for episode in episodes[1:]:
        common &= set(episode['sequence'])
    return dict(operation='episodic/consolidate', episodes=len(episodes),
                schema_features=schema_features,
                common_tokens=sorted(common),
                variable_tokens=sorted({t for e in episodes for t in e['sequence']} - common))


def narrative(spec):
    """Story-role extraction from structured events (item 215)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    events = spec.get('events')
    if not isinstance(events, list) or not 1 <= len(events) <= MAX_EVENTS:
        raise ValueError('events must list 1 to %d entries.' % MAX_EVENTS)
    parsed = []
    for event in events:
        if not isinstance(event, dict) or 'actor' not in event or 'action' not in event:
            raise ValueError('Events need actor and action (target optional).')
        parsed.append(dict(actor=_text(event['actor'], 'actor'),
                           action=_text(event['action'], 'action'),
                           target=_text(event['target'], 'target') if event.get('target') else None,
                           intent=_text(event['intent'], 'intent') if event.get('intent') else None))
    counts = {}
    for event in parsed:
        counts[event['actor']] = counts.get(event['actor'], 0) + 1
    protagonist = max(sorted(counts), key=lambda a: counts[a])
    goals = [e['action'] for e in parsed if e['actor'] == protagonist and e['intent']]
    obstacles = [e for e in parsed if e['actor'] != protagonist]
    # Resolution: final event by the protagonist without an opposing event after it.
    last_idx = max(i for i, e in enumerate(parsed) if e['actor'] == protagonist)
    resolution = parsed[last_idx]['action'] if last_idx == len(parsed) - 1 else None
    return dict(operation='episodic/narrative', protagonist=protagonist,
                goals=goals,
                obstacles=[dict(actor=e['actor'], action=e['action']) for e in obstacles],
                resolution=resolution,
                arc=('complete' if resolution else 'open'),
                event_count=len(parsed),
                note='Rule-based roles over structured events; prose '
                     'interpretation is out of scope.')


_OPERATIONS = {'retrieve': retrieve, 'recombine': recombine,
               'consolidate': consolidate, 'narrative': narrative}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'retrieve')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown episodic operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
