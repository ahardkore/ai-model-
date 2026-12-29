"""Institutional capture modelling and inquiry-cost accounting (439/440/445/412/453/468).

Structured models over caller-supplied metrics — no institution is
scored from vibes: a capture-risk index from declared governance/
funding metrics, a stage trajectory under pressure events, ideological
filtering signals from supplied peer-review metrics, Brier-scored
prediction track records by approach, a chilling-effect cost estimate
with sensitivity ranges, and a suppression-case ledger (445).
"""
import math

MAX_ITEMS = 512
MAX_ROUNDS = 1000

RISK_FACTORS = {
    'funding_concentration': 1.0,
    'governance_opacity': 1.0,
    'revolving_door': 0.8,
    'leadership_homogeneity': 0.8,
    'external_pressure': 0.9,
    'dissent_protection_weakness': 1.0,
    'mission_drift': 0.7,
}


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _unit(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not 0 <= float(value) <= 1:
        raise ValueError('%s must be between 0 and 1.' % label)
    return float(value)


def _stage(score):
    if score < 0.34:
        return 'independent'
    if score < 0.67:
        return 'pressured'
    return 'captured'


def capture_risk(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    metrics = spec.get('metrics')
    if not isinstance(metrics, dict) or not metrics:
        raise ValueError('metrics must map risk factors to 0..1 scores.')
    for key in metrics:
        if key not in RISK_FACTORS:
            raise ValueError('Unknown risk factor: %r (known: %s).'
                             % (key, ', '.join(sorted(RISK_FACTORS))))
    weights = spec.get('weights') or {}
    if not isinstance(weights, dict):
        raise ValueError('weights must map factors to positive numbers.')
    total_w = 0.0
    weighted = 0.0
    for key, value in metrics.items():
        score = _unit(value, key)
        weight = weights.get(key, RISK_FACTORS[key])
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                or not math.isfinite(weight) or float(weight) < 0:
            raise ValueError('Risk weights must be nonnegative numbers.')
        weighted += float(weight) * score
        total_w += float(weight)
    index = weighted / total_w if total_w else 0.0
    return dict(operation='capture/risk', institution=_text(spec.get('institution', 'institution'), 'institution'),
                risk_index=round(index, 6), stage=_stage(index),
                factors={k: round(_unit(v, k), 6) for k, v in sorted(metrics.items())},
                note='Index over supplied metrics only; missing factors are '
                     'excluded, not assumed zero.')


def capture_trajectory(spec):
    """Stage trajectory under a sequence of pressure events (439)."""
    base = capture_risk(spec)
    events = spec.get('events') or []
    if not isinstance(events, list) or len(events) > MAX_ROUNDS:
        raise ValueError('events must list at most %d entries.' % MAX_ROUNDS)
    index = base['risk_index']
    trajectory = [dict(period=0, risk_index=index, stage=_stage(index), event=None)]
    for period, event in enumerate(events, start=1):
        if not isinstance(event, dict):
            raise ValueError('Events need an effect size.')
        effect = event.get('effect')
        if isinstance(effect, bool) or not isinstance(effect, (int, float)) \
                or not math.isfinite(effect) or abs(float(effect)) > 1:
            raise ValueError('Event effect must be a number within +-1.')
        index = min(1.0, max(0.0, index + float(effect)))
        trajectory.append(dict(period=period, risk_index=round(index, 6),
                               stage=_stage(index),
                               event=_text(event['name'], 'event') if event.get('name') else None))
    return dict(operation='capture/trajectory', institution=base['institution'],
                trajectory=trajectory, final_stage=_stage(index),
                note='Effects are caller-supplied increments; the model '
                     'tracks stage transitions, it does not predict them.')


def filtering_signals(spec):
    """Ideological filtering signals in peer review/funding metrics (440)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    metrics = spec.get('metrics') or {}
    if not isinstance(metrics, dict) or not metrics or len(metrics) > 16:
        raise ValueError('metrics must map 1 to 16 signal names to 0..1 scores.')
    known = {'desk_rejection_asymmetry', 'reviewer_pool_homogeneity',
             'funding_topic_concentration', 'citation_ideology_correlation',
             'replication_penalty', 'question_taboo_index'}
    flags = []
    total = 0.0
    for key, value in metrics.items():
        if key not in known:
            raise ValueError('Unknown filtering signal: %r.' % key)
        score = _unit(value, key)
        total += score
        if score >= 0.6:
            flags.append(dict(signal=key, score=round(score, 6),
                              severity='high' if score >= 0.8 else 'moderate'))
    average = total / len(metrics)
    return dict(operation='capture/filtering-signals', mean_signal=round(average, 6),
                flags=flags,
                note='Signals are computed from supplied metrics; the tool '
                     'does not infer filtering from prose tone.')


def track_records(spec):
    """Brier scores by approach label (412)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    records = spec.get('records')
    if not isinstance(records, list) or not records or len(records) > 5000:
        raise ValueError('records must list 1 to 5000 forecasts.')
    groups = {}
    for entry in records:
        if not isinstance(entry, dict) or 'approach' not in entry:
            raise ValueError('Forecasts need approach/probability/outcome.')
        approach = _text(entry['approach'], 'approach')
        prob = _unit(entry.get('probability'), 'forecast probability')
        outcome = entry.get('outcome')
        if isinstance(outcome, bool) or outcome not in (0, 1):
            raise ValueError('Outcomes must be 0 or 1.')
        bucket = groups.setdefault(approach, [])
        bucket.append((prob - int(outcome)) ** 2)
    summary = {}
    for approach, errors in sorted(groups.items()):
        summary[approach] = dict(n=len(errors),
                                 brier=round(sum(errors) / len(errors), 6))
    return dict(operation='capture/track-records', by_approach=summary,
                note='Labels are caller-supplied; Brier rewards calibrated '
                     'accuracy regardless of approach identity.')


def chilling_cost(spec):
    """Expected cost of suppressed inquiry (453), with sensitivity range."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')

    def amount(key, default=0.0):
        value = spec.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or float(value) < 0 or float(value) > 1e15:
            raise ValueError('%s must be a nonnegative finite number.' % key)
        return float(value)

    inquiries = amount('inquiries_per_year')
    chilled = _unit(spec.get('fraction_chilled', 0), 'fraction_chilled')
    value_each = amount('value_per_inquiry')
    careers = amount('careers_affected')
    career_value = amount('value_per_career')
    base = inquiries * chilled * value_each + careers * career_value
    sensitivity = spec.get('sensitivity', 0.5)
    if isinstance(sensitivity, bool) or not isinstance(sensitivity, (int, float)) \
            or not 0 <= float(sensitivity) <= 1:
        raise ValueError('sensitivity must be between 0 and 1.')
    sensitivity = float(sensitivity)
    return dict(operation='capture/chilling-cost',
                expected_cost=round(base, 2),
                range=[round(base * (1 - sensitivity), 2),
                       round(base * (1 + sensitivity), 2)],
                blocked_inquiries=round(inquiries * chilled, 4),
                note='Illustrative accounting over supplied parameters; '
                     'the range reflects parameter uncertainty, not '
                     'measurement error of the inputs themselves.')


def suppression_ledger(spec):
    """Historical suppression cases and vindication delays (445)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    cases = spec.get('cases')
    if not isinstance(cases, list) or not cases or len(cases) > MAX_ITEMS:
        raise ValueError('cases must list 1 to %d entries.' % MAX_ITEMS)
    parsed = []
    for entry in cases:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Cases need name/year/outcome.')
        outcome = entry.get('outcome', 'unresolved')
        if outcome not in ('vindicated', 'refuted', 'unresolved'):
            raise ValueError('Outcome must be vindicated/refuted/unresolved.')
        delay = None
        if outcome == 'vindicated' and entry.get('year_vindicated') is not None \
                and entry.get('year') is not None \
                and isinstance(entry.get('year'), (int, float)) \
                and isinstance(entry.get('year_vindicated'), (int, float)):
            delay = float(entry['year_vindicated']) - float(entry['year'])
        parsed.append(dict(name=_text(entry['name'], 'case'),
                           year=entry.get('year'), outcome=outcome, delay=delay))
    delays = sorted(c['delay'] for c in parsed if c['delay'] is not None)
    if not delays:
        median_delay = None
    elif len(delays) % 2:
        median_delay = delays[len(delays) // 2]
    else:
        median_delay = (delays[len(delays) // 2 - 1] + delays[len(delays) // 2]) / 2
    counts = {}
    for case in parsed:
        counts[case['outcome']] = counts.get(case['outcome'], 0) + 1
    return dict(operation='capture/suppression-ledger', cases=parsed,
                counts=counts, median_vindication_delay=median_delay,
                note='Ledger entries are caller-supplied historical claims; '
                     'the tool aggregates, it does not certify the history.')


_OPERATIONS = {'capture_risk': capture_risk, 'capture_trajectory': capture_trajectory,
               'filtering_signals': filtering_signals, 'track_records': track_records,
               'chilling_cost': chilling_cost, 'suppression_ledger': suppression_ledger}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'capture_risk')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown institutional-capture operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
