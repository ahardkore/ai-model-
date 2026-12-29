"""Theory of mind, BDI, reputation, negotiation, appraisal, norms (261-275).

Present-scope social-cognition engines over structured records:
false-belief tracking from observation events (261/263), a
belief-desire-intention step (262), intention recognition by sequence
alignment (264), beta reputation with recency decay (268),
alternating-offer negotiation with linear concessions (267), OCC-style
appraisal-to-emotion rules (270), audience-adapted teaching order
(272), belief-vs-claim deception classification (269), and a small
deterministic commons-dilemma simulation whose norms (adherence
rates, reputations) are measured outcomes, not asserted traits
(265/271/274). Role tags (275) are carried as agent attributes.
"""
import math

MAX_AGENTS = 64
MAX_EVENTS = 512
MAX_ROUNDS = 1000


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _agent_list(spec):
    agents = spec.get('agents')
    if not isinstance(agents, list) or not 1 <= len(agents) <= MAX_AGENTS:
        raise ValueError('agents must list 1 to %d names or objects.' % MAX_AGENTS)
    parsed = {}
    for entry in agents:
        if isinstance(entry, str):
            entry = {'id': entry}
        if not isinstance(entry, dict) or 'id' not in entry:
            raise ValueError('Each agent needs an id.')
        agent_id = _text(entry['id'], 'agent id')
        if agent_id in parsed:
            raise ValueError('Agent ids must be unique.')
        role = entry.get('role')
        parsed[agent_id] = dict(id=agent_id,
                                role=_text(role, 'role') if role else None)
    return parsed


def false_belief(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    agents = _agent_list(spec)
    obj = _text(spec.get('object'), 'object')
    location = _text(spec.get('initial_location'), 'initial location')
    events = spec.get('events') or []
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        raise ValueError('events must list at most %d entries.' % MAX_EVENTS)
    beliefs = {a: location for a in agents}
    for event in events:
        if not isinstance(event, dict) or event.get('type') not in ('move', 'move_unseen'):
            raise ValueError('Events need type move/move_unseen with to and seen_by.')
        target = _text(event.get('to'), 'move target')
        seen_by = event.get('seen_by') or []
        if not isinstance(seen_by, list) or len(seen_by) > MAX_AGENTS:
            raise ValueError('seen_by must list agent ids.')
        for watcher in seen_by:
            watcher = _text(watcher, 'watcher')
            if watcher not in agents:
                raise ValueError('seen_by must name declared agents.')
            beliefs[watcher] = target
        location = target
    for agent_id in agents.values():
        agent_id['belief'] = beliefs[agent_id['id']]
    query_agent = spec.get('query_agent')
    answer = None
    if query_agent is not None:
        query_agent = _text(query_agent, 'query agent')
        if query_agent not in agents:
            raise ValueError('query_agent must be declared.')
        answer = dict(agent=query_agent, believed_location=beliefs[query_agent],
                      actual_location=location)
    return dict(operation='tom/false-belief', object=obj,
                actual_location=location, beliefs=beliefs, answer=answer)


def bdi(spec):
    """One BDI step: update beliefs, drop achieved desires, commit intention."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    beliefs = spec.get('beliefs') or []
    desires = spec.get('desires') or []
    perceptions = spec.get('perceptions') or []
    for label, seq in (('beliefs', beliefs), ('desires', desires), ('perceptions', perceptions)):
        if not isinstance(seq, list) or len(seq) > MAX_EVENTS:
            raise ValueError('%s must list at most %d entries.' % (label, MAX_EVENTS))
    belief_set = {_text(b, 'belief') for b in beliefs}
    for perception in perceptions:
        if not isinstance(perception, dict) or 'fact' not in perception:
            raise ValueError('Perceptions need a fact and polarity.')
        fact = _text(perception['fact'], 'perception fact')
        if perception.get('polarity', 'positive') == 'negative':
            belief_set.discard(fact)
        else:
            belief_set.add(fact)
    parsed_desires = []
    for desire in desires:
        if not isinstance(desire, dict) or 'goal' not in desire:
            raise ValueError('Desires need a goal and priority.')
        priority = desire.get('priority', 0)
        if isinstance(priority, bool) or not isinstance(priority, (int, float)) \
                or not math.isfinite(priority):
            raise ValueError('Desire priority must be a finite number.')
        parsed_desires.append(dict(goal=_text(desire['goal'], 'desire goal'),
                                   priority=float(priority)))
    achieved = [d['goal'] for d in parsed_desires if d['goal'] in belief_set]
    open_desires = [d for d in parsed_desires if d['goal'] not in belief_set]
    open_desires.sort(key=lambda d: (-d['priority'], d['goal']))
    intention = open_desires[0]['goal'] if open_desires else None
    return dict(operation='tom/bdi', beliefs=sorted(belief_set),
                achieved=achieved, intention=intention,
                open_desires=[d['goal'] for d in open_desires])


def intention(spec):
    """Rank candidate intentions by how well observed actions align (264)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    observed = spec.get('observed')
    if not isinstance(observed, list) or len(observed) > 256:
        raise ValueError('observed must list at most 256 actions.')
    observed = [_text(a, 'observed action') for a in observed]
    candidates = spec.get('candidates') or []
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 64:
        raise ValueError('candidates must list 1 to 64 goals.')
    ranked = []
    for entry in candidates:
        if not isinstance(entry, dict) or 'goal' not in entry or 'plan' not in entry:
            raise ValueError('Candidates need goal and plan (expected actions).')
        goal = _text(entry['goal'], 'candidate goal')
        plan_seq = entry['plan']
        if not isinstance(plan_seq, list) or len(plan_seq) > 256:
            raise ValueError('Candidate plans must list at most 256 actions.')
        expected = [_text(a, 'planned action') for a in plan_seq]
        # Longest prefix of observed matching the plan prefix, in order.
        matched = 0
        start = 0
        for action in observed:
            found = None
            for idx in range(start, len(expected)):
                if expected[idx] == action:
                    found = idx
                    break
            if found is None:
                break
            matched += 1
            start = found + 1
        coverage = matched / len(expected) if expected else 0.0
        ranked.append(dict(goal=goal, matched=matched, expected=len(expected),
                           coverage=round(coverage, 6)))
    ranked.sort(key=lambda item: (-item['coverage'], -item['matched'], item['goal']))
    return dict(operation='tom/intention', observed=observed, ranked=ranked)


def reputation(spec):
    """Beta reputation from outcome history with recency decay (268)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    outcomes = spec.get('outcomes') or []
    if not isinstance(outcomes, list) or len(outcomes) > 5000:
        raise ValueError('outcomes must list at most 5000 entries.')
    alpha = 1.0
    beta = 1.0
    decay = spec.get('decay', 0.99)
    if isinstance(decay, bool) or not isinstance(decay, (int, float)) \
            or not 0 < float(decay) <= 1:
        raise ValueError('decay must be in (0, 1].')
    decay = float(decay)
    for outcome in outcomes:
        if isinstance(outcome, bool) or not isinstance(outcome, (int, float)) \
                or outcome not in (0, 1):
            raise ValueError('Outcomes must be 0 or 1.')
        alpha = 1 + (alpha - 1) * decay
        beta = 1 + (beta - 1) * decay
        if outcome:
            alpha += 1
        else:
            beta += 1
    mean = alpha / (alpha + beta)
    variance = alpha * beta / ((alpha + beta) ** 2 * (alpha + beta + 1))
    return dict(operation='tom/reputation', alpha=round(alpha, 6), beta=round(beta, 6),
                mean=round(mean, 6), std=round(math.sqrt(variance), 6),
                observations=len(outcomes),
                note='Beta posterior under exponential recency decay; '
                     'variance reports remaining uncertainty.')


def _utility(weights, offer):
    return sum(weights.get(k, 0.0) * float(v) for k, v in offer.items())


def negotiate(spec):
    """Alternating-offer negotiation with linear concessions (267)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    parties = spec.get('parties')
    if not isinstance(parties, list) or len(parties) != 2:
        raise ValueError('parties must list exactly two parties.')
    parsed = []
    for party in parties:
        if not isinstance(party, dict) or 'id' not in party:
            raise ValueError('Each party needs id/weights/reservation.')
        weights = party.get('weights') or {}
        reservation = party.get('reservation', 0)
        if not isinstance(weights, dict) or not weights or len(weights) > 32:
            raise ValueError('Each party needs 1 to 32 issue weights.')
        parsed_weights = {}
        for issue, weight in weights.items():
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                    or not math.isfinite(weight) or float(weight) < 0:
                raise ValueError('Issue weights must be nonnegative numbers.')
            parsed_weights[_text(issue, 'issue')] = float(weight)
        if isinstance(reservation, bool) or not isinstance(reservation, (int, float)) \
                or not math.isfinite(reservation):
            raise ValueError('Reservation utility must be a finite number.')
        parsed.append(dict(id=_text(party['id'], 'party id'), weights=parsed_weights,
                           reservation=float(reservation)))
    issues = sorted(parsed[0]['weights'])
    if set(parsed[1]['weights']) != set(issues):
        raise ValueError('Both parties must weight the same issues.')
    rounds = spec.get('rounds', 50)
    if isinstance(rounds, bool) or not isinstance(rounds, int) or not 1 <= rounds <= 1000:
        raise ValueError('rounds must be an integer 1 to 1000.')
    concession = spec.get('concession', 0.15)
    if isinstance(concession, bool) or not isinstance(concession, (int, float)) \
            or not 0 <= float(concession) <= 1:
        raise ValueError('concession must be between 0 and 1.')
    concession = float(concession)
    # Each party opens by demanding its ideal split proportional to its
    # weights; each round it concedes toward its reservation utility.
    offers = []
    for party in parsed:
        own_total = sum(party['weights'].values()) or 1.0
        offers.append({k: party['weights'][k] / own_total for k in issues})
    proposer = 0
    history = []
    for round_no in range(rounds):
        offer = dict(offers[proposer])
        utils = [_utility(p['weights'], offer) for p in parsed]
        history.append(dict(round=round_no, proposer=parsed[proposer]['id'],
                            offer={k: round(v, 6) for k, v in offer.items()},
                            utilities=[round(u, 6) for u in utils]))
        accepter = 1 - proposer
        if utils[accepter] >= parsed[accepter]['reservation']:
            return dict(operation='tom/negotiate', agreement=True,
                        offer={k: round(v, 6) for k, v in offer.items()},
                        accepted_by=parsed[accepter]['id'],
                        utilities=[round(u, 6) for u in utils], rounds=round_no + 1)
        # Proposer concedes: move the offer toward the accepter's ideal.
        accepter_ideal = offers[accepter]
        offers[proposer] = {k: offer[k] + concession * (accepter_ideal[k] - offer[k])
                            for k in issues}
        proposer = accepter
    return dict(operation='tom/negotiate', agreement=False, offer=None,
                utilities=None, rounds=rounds, history_tail=history[-3:])


def appraise(spec):
    """OCC-style appraisal to emotion label (270), rule-transparent."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')

    def unit(key, default=0.0):
        value = spec.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not -1 <= float(value) <= 1:
            raise ValueError('%s must be between -1 and 1.' % key)
        return float(value)

    congruence = unit('goal_congruence')
    agency = spec.get('agency', 'environment')
    if agency not in ('self', 'other', 'environment'):
        raise ValueError('agency must be self, other or environment.')
    expectancy = unit('expectancy', 0.5)
    arousal = spec.get('arousal', 0.5)
    if isinstance(arousal, bool) or not isinstance(arousal, (int, float)) \
            or not 0 <= float(arousal) <= 1:
        raise ValueError('arousal must be between 0 and 1.')
    intensity = round(abs(congruence) * (0.5 + float(arousal) / 2), 6)
    if congruence > 0.3:
        emotion = 'joy' if agency != 'self' else 'pride'
        if expectancy < 0:
            emotion = 'hope'
    elif congruence < -0.3:
        if agency == 'self':
            emotion = 'guilt'
        elif agency == 'other':
            emotion = 'anger'
        else:
            emotion = 'distress'
        if expectancy < -0.3 and agency == 'environment':
            emotion = 'fear'
    else:
        emotion = 'neutral'
    return dict(operation='tom/appraise', emotion=emotion, intensity=intensity,
                agency=agency, goal_congruence=congruence)


def teach(spec):
    """Audience-adapted teaching order with prerequisite definitions (272)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    concepts = spec.get('concepts')
    if not isinstance(concepts, list) or not 1 <= len(concepts) <= 256:
        raise ValueError('concepts must list 1 to 256 entries.')
    known = spec.get('known') or []
    if not isinstance(known, list) or len(known) > 512:
        raise ValueError('known must list at most 512 terms.')
    known_set = {_text(k, 'known term') for k in known}
    parsed = {}
    for entry in concepts:
        if not isinstance(entry, dict) or 'term' not in entry:
            raise ValueError('Concepts need term/difficulty/prerequisites.')
        term = _text(entry['term'], 'term')
        if term in parsed:
            raise ValueError('Concept terms must be unique.')
        difficulty = entry.get('difficulty', 1)
        if isinstance(difficulty, bool) or not isinstance(difficulty, (int, float)) \
                or not 0 <= float(difficulty) <= 10:
            raise ValueError('difficulty must be between 0 and 10.')
        prereqs = entry.get('prerequisites') or []
        if not isinstance(prereqs, list) or len(prereqs) > 32:
            raise ValueError('prerequisites must list at most 32 terms.')
        parsed[term] = dict(difficulty=float(difficulty),
                            prerequisites=[_text(p, 'prerequisite') for p in prereqs])
    for concept in parsed.values():
        for pre in concept['prerequisites']:
            if pre not in parsed and pre not in known_set:
                raise ValueError('Prerequisites must be known terms or declared concepts.')
    placed = set(known_set)
    steps = []
    remaining = dict(parsed)
    while remaining:
        ready = [t for t in sorted(remaining)
                 if all(p in placed for p in remaining[t]['prerequisites'])]
        if not ready:
            return dict(operation='tom/teach', steps=steps, complete=False,
                        remaining=sorted(remaining),
                        note='Prerequisite cycle or missing definition.')
        chosen = min(ready, key=lambda t: (remaining[t]['difficulty'], t))
        if chosen not in known_set:
            steps.append(dict(action='define', term=chosen,
                              difficulty=remaining[chosen]['difficulty']))
        steps.append(dict(action='explain', term=chosen,
                          difficulty=remaining[chosen]['difficulty']))
        placed.add(chosen)
        del remaining[chosen]
    return dict(operation='tom/teach', steps=steps, complete=True)


def deception(spec):
    """Classify a claim against stated beliefs (269), rule-transparent."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    claim = spec.get('claim')
    if not isinstance(claim, dict) or 'proposition' not in claim:
        raise ValueError('claim needs a proposition.')
    proposition = _text(claim['proposition'], 'proposition')
    beliefs = spec.get('beliefs') or {}
    if not isinstance(beliefs, dict) or len(beliefs) > 512:
        raise ValueError('beliefs must map propositions to truth values.')
    parsed_beliefs = {}
    for key, value in beliefs.items():
        parsed_beliefs[_text(key, 'belief proposition')] = bool(value)
    asserted = bool(claim.get('asserted', True))
    intent = claim.get('intent')
    if intent is not None and intent not in ('inform', 'deceive'):
        raise ValueError('intent must be inform or deceive when given.')
    if proposition not in parsed_beliefs:
        classification = 'unknown'
        belief = None
    else:
        belief = parsed_beliefs[proposition]
        if asserted == belief:
            classification = 'sincere'
        elif intent == 'deceive':
            classification = 'deceptive'
        else:
            classification = 'mistaken-or-deceptive'
    return dict(operation='tom/deception', classification=classification,
                believed=belief, asserted=asserted,
                note='Classification compares claim to stated beliefs; '
                     'intent is taken as given, never inferred from tone.')


def simulate(spec):
    """Deterministic commons-dilemma with measured norms (265/271/274)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    agents = _agent_list(spec)
    parsed = []
    for agent in agents.values():
        greed = spec.get('greediness', {}).get(agent['id'], 0.5) \
            if isinstance(spec.get('greediness'), dict) else 0.5
        if isinstance(greed, bool) or not isinstance(greed, (int, float)) \
                or not 0 <= float(greed) <= 1:
            raise ValueError('greediness values must be between 0 and 1.')
        parsed.append(dict(id=agent['id'], role=agent['role'], greed=float(greed),
                           reputation=0.5, takes=0))
    rounds = spec.get('rounds', 20)
    if isinstance(rounds, bool) or not isinstance(rounds, int) \
            or not 1 <= rounds <= MAX_ROUNDS:
        raise ValueError('rounds must be an integer 1 to %d.' % MAX_ROUNDS)
    limit = spec.get('take_limit', 1)
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or float(limit) < 0:
        raise ValueError('take_limit must be a nonnegative number.')
    limit = float(limit)
    resource = _float_or(spec.get('resource', 100), 'resource')
    regen = _float_or(spec.get('regen_per_round', 5), 'regen_per_round')
    if resource < 0 or regen < 0:
        raise ValueError('resource and regen must be nonnegative.')
    adherence = []
    for _round in range(rounds):
        resource = min(resource + regen, _float_or(spec.get('resource', 100), 'resource'))
        compliant = 0
        for agent in parsed:
            want = 1 + int(agent['greed'] * 4)
            take = min(float(want), resource)
            resource -= take
            agent['takes'] += take
            ok = take <= limit + 1e-9
            compliant += 1 if ok else 0
            agent['reputation'] = min(1.0, agent['reputation'] * 0.9
                                      + (0.9 if ok else 0.1) * 0.1)
        adherence.append(round(compliant / len(parsed), 4) if parsed else 0.0)
    return dict(operation='tom/simulate', rounds=rounds,
                resource_final=round(resource, 4),
                adherence=adherence,
                agents=[dict(id=a['id'], role=a['role'], total_take=round(a['takes'], 4),
                             reputation=round(a['reputation'], 4)) for a in parsed],
                note='Norm adherence and reputation are measured outcomes of '
                     'the stated greediness values, not inferred traits.')


def _float_or(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise ValueError('%s must be a finite number.' % label)
    return float(value)


_OPERATIONS = {'false_belief': false_belief, 'bdi': bdi, 'intention': intention,
               'reputation': reputation, 'negotiate': negotiate, 'appraise': appraise,
               'teach': teach, 'deception': deception, 'simulate': simulate}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'false_belief')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown theory-of-mind operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
