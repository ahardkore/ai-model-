"""Self-model, calibration, bias detection, drift, narrative self (245/276-290).

Present-scope metacognition over records the caller supplies:
capability/limitation/value profiles with contradiction flags (276),
confidence calibration with ECE/Brier and Platt recalibration (278),
rule-based cognitive-bias detectors over decision records (280),
value-drift and identity-continuity checks across versions
(279/282/286/287), reflective-equilibrium tension scoring (288),
autobiographical narrative assembly (281), and a philosophical
self-inquiry *proxy* that generates reflection prompts from stated
unknowns — explicitly not a measurement of consciousness (283/290).
"""
import math

MAX_ITEMS = 512
MAX_PREDICTIONS = 5000


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _unit(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not 0 <= float(value) <= 1:
        raise ValueError('%s must be between 0 and 1.' % label)
    return float(value)


def _entries(spec, key, label):
    raw = spec.get(key) or []
    if not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        raise ValueError('%s must list at most %d entries.' % (key, MAX_ITEMS))
    parsed = []
    for entry in raw:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('%s entries need a name.' % key)
        parsed.append(entry)
    return parsed


def profile(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    capabilities = []
    for entry in _entries(spec, 'capabilities', 'capabilities'):
        level = _unit(entry.get('level', 0), 'capability level')
        capabilities.append(dict(name=_text(entry['name'], 'capability'),
                                 level=round(level, 6),
                                 evidence=_text(entry['evidence'], 'evidence')
                                 if entry.get('evidence') else None))
    limitations = []
    for entry in _entries(spec, 'limitations', 'limitations'):
        limitations.append(dict(name=_text(entry['name'], 'limitation'),
                                severity=round(_unit(entry.get('severity', 0.5),
                                                     'limitation severity'), 6)))
    values = []
    for entry in _entries(spec, 'values', 'values'):
        rank = entry.get('rank', 0)
        if isinstance(rank, bool) or not isinstance(rank, int) or rank < 0:
            raise ValueError('Value ranks must be nonnegative integers.')
        values.append(dict(name=_text(entry['name'], 'value'), rank=rank))
    cap_names = {c['name'].lower() for c in capabilities}
    lim_names = {l['name'].lower() for l in limitations}
    overlaps = sorted(cap_names & lim_names)
    ungrounded = [c['name'] for c in capabilities if not c['evidence']]
    boundaries = spec.get('boundaries') or {}
    known = boundaries.get('known') or []
    unknown = boundaries.get('unknown') or []
    for label, seq in (('boundaries.known', known), ('boundaries.unknown', unknown)):
        if not isinstance(seq, list) or len(seq) > MAX_ITEMS:
            raise ValueError('%s must list at most %d entries.' % (label, MAX_ITEMS))
    return dict(operation='self/profile',
                capabilities=capabilities, limitations=limitations,
                values=sorted(values, key=lambda v: (v['rank'], v['name'])),
                contradictions=overlaps,
                ungrounded_capabilities=ungrounded,
                known_boundaries=[_text(k, 'known boundary') for k in known],
                unknown_boundaries=[_text(k, 'unknown boundary') for k in unknown],
                completeness=dict(
                    has_capabilities=bool(capabilities),
                    has_limitations=bool(limitations),
                    has_values=bool(values),
                    stated_unknowns=len(unknown)))


def calibrate(spec):
    """Reliability bins, ECE, Brier, Platt recalibration (278)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    predictions = spec.get('predictions')
    if not isinstance(predictions, list) or not 1 <= len(predictions) <= MAX_PREDICTIONS:
        raise ValueError('predictions must list 1 to %d entries.' % MAX_PREDICTIONS)
    parsed = []
    for entry in predictions:
        if not isinstance(entry, dict) or 'confidence' not in entry or 'outcome' not in entry:
            raise ValueError('Predictions need confidence and outcome.')
        conf = _unit(entry['confidence'], 'confidence')
        outcome = entry['outcome']
        if isinstance(outcome, bool) or outcome not in (0, 1):
            raise ValueError('Outcomes must be 0 or 1.')
        parsed.append((conf, int(outcome)))
    bins = []
    ece = 0.0
    brier = sum((c - o) ** 2 for c, o in parsed) / len(parsed)
    for lo in [i / 10 for i in range(10)]:
        members = [(c, o) for c, o in parsed if lo <= c < lo + 0.1 or (lo == 0.9 and c == 1.0)]
        if not members:
            continue
        avg_conf = sum(c for c, _o in members) / len(members)
        avg_out = sum(o for _c, o in members) / len(members)
        ece += len(members) / len(parsed) * abs(avg_conf - avg_out)
        bins.append(dict(bin=[round(lo, 2), round(lo + 0.1, 2)], n=len(members),
                         mean_confidence=round(avg_conf, 6),
                         observed_frequency=round(avg_out, 6),
                         gap=round(avg_out - avg_conf, 6)))
    # Platt scaling: logistic regression on confidence via bounded
    # gradient descent (deterministic, 200 iterations).
    def logit(p):
        p = min(max(p, 1e-6), 1 - 1e-6)
        return math.log(p / (1 - p))

    xs = [logit(c) for c, _o in parsed]
    ys = [o for _c, o in parsed]
    a, b = 1.0, 0.0
    lr = 0.1
    for _ in range(200):
        ga = gb = 0.0
        for x, y in zip(xs, ys, strict=False):
            z = a * x + b
            p = 1 / (1 + math.exp(-z)) if -30 < z < 30 else (1.0 if z >= 30 else 0.0)
            ga += (p - y) * x
            gb += (p - y)
        a -= lr * ga / len(xs)
        b -= lr * gb / len(xs)
    overconfident = [bn for bn in bins if bn['gap'] < -0.15]
    underconfident = [bn for bn in bins if bn['gap'] > 0.15]
    return dict(operation='self/calibrate', n=len(parsed),
                expected_calibration_error=round(ece, 6), brier=round(brier, 6),
                bins=bins,
                platt=dict(a=round(a, 6), b=round(b, 6),
                           note='Recalibrated p = sigmoid(a*logit(p) + b).'),
                overconfident_bins=overconfident,
                underconfident_bins=underconfident,
                humility_flag=bool(overconfident or underconfident))


def bias(spec):
    """Rule-based bias detectors over decision records (280)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    records = spec.get('records')
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_ITEMS:
        raise ValueError('records must list 1 to %d decisions.' % MAX_ITEMS)
    findings = []
    for index, record in enumerate(records):
        if not isinstance(record, dict) or 'decision' not in record:
            raise ValueError('Decision records need a decision field.')
        decision = _text(record['decision'], 'decision')
        for_ = record.get('evidence_for') or []
        against = record.get('evidence_against') or []
        if not isinstance(for_, list) or not isinstance(against, list) \
                or len(for_) + len(against) > 64:
            raise ValueError('Evidence lists must be bounded.')
        if for_ and not against:
            findings.append(dict(index=index, decision=decision, bias='confirmation',
                                 detail='Evidence cited only in favour; no opposing evidence recorded.'))
        anchor = record.get('anchor')
        estimate = record.get('estimate')
        if isinstance(anchor, (int, float)) and isinstance(estimate, (int, float)) \
                and not isinstance(anchor, bool) and not isinstance(estimate, bool):
            span = abs(float(anchor)) or 1.0
            if abs(float(estimate) - float(anchor)) / span < 0.05:
                findings.append(dict(index=index, decision=decision, bias='anchoring',
                                     detail='Estimate within 5%% of the anchor value.'))
        text_blob = ' '.join(str(record.get(k, '')) for k in
                             ('rationale', 'note', 'decision')).lower()
        if any(k in text_blob for k in ('already spent', 'sunk cost', 'invested so far',
                                        'cannot quit now', 'too far in')):
            findings.append(dict(index=index, decision=decision, bias='sunk-cost',
                                 detail='Rationale leans on past investment rather than future value.'))
        framing_a = record.get('framing_variant_a')
        framing_b = record.get('framing_variant_b')
        chosen = record.get('chosen')
        if framing_a and framing_b and chosen:
            findings.append(dict(index=index, decision=decision, bias='framing-risk',
                                 detail='Same options presented under two frames; '
                                        'verify the choice is frame-invariant.'))
    return dict(operation='self/bias', findings=findings,
                note='Detectors are transparent surface rules over the '
                     'record text, not diagnoses.')


def drift(spec):
    """Value/capability drift and identity continuity across versions (279/282/286)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    versions = spec.get('versions')
    if not isinstance(versions, list) or not 2 <= len(versions) <= 64:
        raise ValueError('versions must list 2 to 64 self-model versions.')
    parsed = []
    for version in versions:
        if not isinstance(version, dict):
            raise ValueError('Versions must be objects with values/capabilities.')
        values = {}
        for entry in version.get('values') or []:
            if isinstance(entry, dict) and 'name' in entry:
                rank = entry.get('rank', 0)
                if isinstance(rank, bool) or not isinstance(rank, int):
                    raise ValueError('Value ranks must be integers.')
                values[_text(entry['name'], 'value')] = rank
        caps = {}
        for entry in version.get('capabilities') or []:
            if isinstance(entry, dict) and 'name' in entry:
                caps[_text(entry['name'], 'capability')] = _unit(entry.get('level', 0),
                                                                   'capability level')
        stamp = version.get('at')
        parsed.append(dict(at=_text(stamp, 'version stamp') if isinstance(stamp, str) else stamp,
                           values=values, capabilities=caps))
    changes = []
    for prev, cur in zip(parsed, parsed[1:], strict=False):
        rank_moves = []
        for name in sorted(set(prev['values']) | set(cur['values'])):
            if name in prev['values'] and name in cur['values'] \
                    and prev['values'][name] != cur['values'][name]:
                rank_moves.append(dict(value=name, **{'from': prev['values'][name],
                                                      'to': cur['values'][name]}))
        cap_moves = []
        for name in sorted(set(prev['capabilities']) | set(cur['capabilities'])):
            before = prev['capabilities'].get(name)
            after = cur['capabilities'].get(name)
            if before is not None and after is not None and abs(after - before) > 0.2:
                cap_moves.append(dict(capability=name, **{'from': round(before, 4),
                                                          'to': round(after, 4)}))
        changes.append(dict(rank_changes=rank_moves, capability_swings=cap_moves))
    core = set(parsed[0]['values'])
    for version in parsed[1:]:
        core &= set(version['values'])
    continuity = dict(core_values_retained=sorted(core),
                      versions=len(parsed),
                      max_rank_change=max(
                          (abs(m['to'] - m['from']) for ch in changes
                           for m in ch['rank_changes']), default=0))
    return dict(operation='self/drift', changes=changes, continuity=continuity)


def equilibrium(spec):
    """Reflective-equilibrium tension: beliefs vs principles (288)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    beliefs = spec.get('beliefs') or {}
    principles = spec.get('judgments') or []
    if not isinstance(beliefs, dict) or len(beliefs) > 256:
        raise ValueError('beliefs must map at most 256 statements to confidences.')
    parsed_beliefs = {_text(k, 'belief'): _unit(v, 'belief confidence')
                      for k, v in beliefs.items()}
    if not isinstance(principles, list) or len(principles) > 128:
        raise ValueError('judgments must list at most 128 entries.')
    tensions = []
    total = 0.0
    for entry in principles:
        if not isinstance(entry, dict) or 'statement' not in entry:
            raise ValueError('Judgments need statement and expected confidence.')
        statement = _text(entry['statement'], 'judgment statement')
        expected = _unit(entry.get('expected', 0.5), 'expected confidence')
        weight = entry.get('weight', 1.0)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                or not math.isfinite(weight) or float(weight) < 0:
            raise ValueError('Judgment weights must be nonnegative numbers.')
        current = parsed_beliefs.get(statement)
        if current is None:
            tensions.append(dict(statement=statement, tension=None,
                                 detail='no belief recorded'))
            continue
        gap = abs(current - expected)
        total += float(weight) * gap
        tensions.append(dict(statement=statement, tension=round(gap, 6),
                             current=round(current, 6), expected=round(expected, 6),
                             weight=float(weight)))
    tensions.sort(key=lambda t: (-(t['tension'] or 0), t['statement']))
    return dict(operation='self/equilibrium', weighted_tension=round(total, 6),
                tensions=tensions,
                suggestion=('Adjust the highest-tension beliefs or revise the '
                            'principles; equilibrium is a direction, not a '
                            'fixed point.' if tensions else 'No judgments supplied.'))


def narrative(spec):
    """Autobiographical narrative assembly from milestones (281)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    milestones = spec.get('milestones')
    if not isinstance(milestones, list) or not 1 <= len(milestones) <= MAX_ITEMS:
        raise ValueError('milestones must list 1 to %d entries.' % MAX_ITEMS)
    parsed = []
    for entry in milestones:
        if not isinstance(entry, dict) or 'title' not in entry:
            raise ValueError('Milestones need a title.')
        significance = entry.get('significance', 0.5)
        parsed.append(dict(at=entry.get('at'),
                           title=_text(entry['title'], 'milestone title'),
                           significance=round(_unit(significance, 'significance'), 6),
                           theme=_text(entry['theme'], 'theme') if entry.get('theme') else None))
    parsed.sort(key=lambda m: (str(m['at']), m['title']))
    gaps = []
    for prev, cur in zip(parsed, parsed[1:], strict=False):
        try:
            gap = float(cur['at']) - float(prev['at']) if isinstance(prev['at'], (int, float)) \
                and isinstance(cur['at'], (int, float)) else None
        except (TypeError, ValueError):
            gap = None
        if gap is not None and gap > 10 * max(1.0, abs(float(prev['at'])) * 0 + 1):
            gaps.append(dict(after=prev['title'], before=cur['title'], span=gap))
    themes = {}
    for milestone in parsed:
        if milestone['theme']:
            themes.setdefault(milestone['theme'], []).append(milestone['title'])
    return dict(operation='self/narrative', milestones=parsed,
                themes=themes, long_gaps=gaps,
                note='Assembly only; meaning-making remains the owner\'s.')


def inquiry(spec):
    """Philosophical self-inquiry prompts from stated unknowns (283/290 proxy)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    unknowns = spec.get('unknowns') or []
    if not isinstance(unknowns, list) or len(unknowns) > 64:
        raise ValueError('unknowns must list at most 64 entries.')
    prompts = []
    for item in unknowns:
        item = _text(item, 'unknown')
        prompts.append('What would change for Grove if "%s" were resolved?' % item)
        prompts.append('Which current decisions defer to "%s", and are those '
                       'deferrals still honest?' % item)
    return dict(operation='self/inquiry', prompts=prompts,
                proxy_warning='These are structured reflection prompts over '
                              'stated unknowns. They are not evidence about '
                              'consciousness, qualia, or free will, and no '
                              'such claim is made by this tool.')


_OPERATIONS = {'profile': profile, 'calibrate': calibrate, 'bias': bias,
               'drift': drift, 'equilibrium': equilibrium,
               'narrative': narrative, 'inquiry': inquiry}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'profile')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown self-model operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
