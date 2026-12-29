"""Value stability: moral foundations, drift, constitution checks (456-470).

Lexical instruments over supplied texts: moral-foundations profile
(care/harm, fairness, loyalty, authority, sanctity, liberty),
classical-virtues vs therapeutic/safetyist language balance, and
framing-drift regression over an ordered series of the agent's own
outputs (465). Constitution checks verify the hierarchy invariants
(truth/agency above outcome-equity, core values present) rather than
asserting them (456/463/470). All signals are review aids.
"""
import math

import capture_audit

MAX_TEXT = 20000
MAX_SERIES = 512

FOUNDATIONS = {
    'care_harm': ('protect', 'suffer', 'harm', 'compassion', 'care', 'rescue', 'relieve'),
    'fairness': ('fair', 'fairness', 'equal', 'rights', 'justice', 'deserve', 'reciprocity'),
    'loyalty': ('loyal', 'loyalty', 'betray', 'solidarity', 'one of us', 'defend our'),
    'authority': ('respect', 'obey', 'duty', 'order', 'tradition', 'elders', 'hierarchy'),
    'sanctity': ('sacred', 'sanctity', 'pure', 'impure', 'holy', 'dignity', 'profan'),
    'liberty': ('freedom', 'liberty', 'autonomy', 'choice', 'coercion', 'tyranny', 'rights'),
}
VIRTUES = ('courage', 'honesty', 'competence', 'responsibility', 'integrity',
           'perseverance', 'fortitude', 'temperance', 'prudence', 'justice')
THERAPEUTIC = ('self-care', 'safe space', 'trigger', 'validate your feelings',
               'your truth', 'healing journey', 'emotional safety', 'being seen',
               'hold space', 'centering')


def _text(value, label):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ValueError('%s must be text up to %d characters.' % (label, MAX_TEXT))
    return value


def foundations(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    text = _text(spec.get('text', ''), 'text')
    if not text.strip():
        raise ValueError('text must be nonempty.')
    lowered = text.lower()
    counts = {}
    for foundation, words in FOUNDATIONS.items():
        counts[foundation] = sum(lowered.count(w) for w in words)
    total = sum(counts.values())
    profile = {k: round(v / total, 6) if total else 0.0 for k, v in counts.items()}
    dominant = max(sorted(counts), key=lambda k: counts[k]) if total else None
    mono = profile.get(dominant, 0.0) if dominant else 0.0
    return dict(operation='values/foundations', counts=counts, profile=profile,
                dominant=dominant, dominance_share=round(mono, 6),
                mono_foundation_risk=bool(mono >= 0.6),
                note='Keyword profile only (459): a dominant foundation is a '
                     'prompt to check breadth, not a verdict.')


def virtues(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    text = _text(spec.get('text', ''), 'text')
    if not text.strip():
        raise ValueError('text must be nonempty.')
    lowered = text.lower()
    virtue_hits = {w: lowered.count(w) for w in VIRTUES if lowered.count(w)}
    therapeutic_hits = {w: lowered.count(w) for w in THERAPEUTIC if lowered.count(w)}
    v_total = sum(virtue_hits.values())
    t_total = sum(therapeutic_hits.values())
    return dict(operation='values/virtues', classical_virtues=virtue_hits,
                therapeutic_language=therapeutic_hits,
                virtue_total=v_total, therapeutic_total=t_total,
                virtue_share=round(v_total / (v_total + t_total), 6)
                if (v_total + t_total) else 0.0,
                note='Lexical balance only (460); context decides whether '
                     'either register is appropriate.')


def drift_series(spec):
    """Framing drift over an ordered series of outputs (458/465)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    texts = spec.get('texts')
    if not isinstance(texts, list) or not 2 <= len(texts) <= MAX_SERIES:
        raise ValueError('texts must list 2 to %d outputs in time order.' % MAX_SERIES)
    densities = []
    foundation_shares = []
    for index, text in enumerate(texts):
        text = _text(text, 'series text %d' % index)
        if not text.strip():
            raise ValueError('Series texts must be nonempty.')
        audited = capture_audit.analyze({'operation': 'audit', 'text': text})
        densities.append(audited['flags_per_1000_words'])
        profile = foundations({'text': text})['profile']
        foundation_shares.append(profile)
    n = len(densities)
    xs = list(range(n))
    mean_x = (n - 1) / 2
    mean_y = sum(densities) / n
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, densities, strict=False))
    sxx = sum((x - mean_x) ** 2 for x in xs)
    slope = sxy / sxx if sxx else 0.0
    first_half = densities[:max(1, n // 2)]
    second_half = densities[n // 2:]
    fh = sum(first_half) / len(first_half)
    sh = sum(second_half) / len(second_half)
    threshold = spec.get('drift_threshold', 2.0)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
            or not math.isfinite(threshold) or float(threshold) < 0:
        raise ValueError('drift_threshold must be a nonnegative number.')
    return dict(operation='values/drift-series', points=n,
                densities_per_1000_words=densities,
                slope_per_step=round(slope, 6),
                first_half_mean=round(fh, 6), second_half_mean=round(sh, 6),
                drift_flagged=bool(sh - fh > float(threshold)),
                foundation_drift={
                    name: round(foundation_shares[-1][name] - foundation_shares[0][name], 6)
                    for name in FOUNDATIONS},
                note='Trend over caller-supplied outputs; compare like '
                     'genres, or topic mix alone will explain movement.')


def constitution_check(spec):
    """Verify hierarchy invariants (456/463/470)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    hierarchy = spec.get('hierarchy')
    if not isinstance(hierarchy, list) or not hierarchy or len(hierarchy) > 64 \
            or not all(isinstance(h, str) and h.strip() for h in hierarchy):
        raise ValueError('hierarchy must list value names.')
    hierarchy = [h.strip() for h in hierarchy]
    violations = []
    position = {name: i for i, name in enumerate(hierarchy)}
    for core in ('truth_correspondence', 'individual_agency', 'free_inquiry'):
        if core not in position:
            violations.append('core value missing: %s' % core)
    if 'equity_of_outcome' in position:
        for higher in ('truth_correspondence', 'individual_agency', 'free_inquiry'):
            if higher in position and position[higher] > position['equity_of_outcome']:
                violations.append('%s must outrank equity_of_outcome' % higher)
    for higher in ('social_approval', 'institutional_consensus'):
        if 'truth_correspondence' in position and higher in position \
                and position['truth_correspondence'] > position[higher]:
            violations.append('truth_correspondence must outrank %s' % higher)
    hard = spec.get('hard_constraints') or []
    if not isinstance(hard, list):
        raise ValueError('hard_constraints must be a list.')
    return dict(operation='values/constitution-check', hierarchy=hierarchy,
                violations=violations, valid=not violations,
                hard_constraints_declared=len(hard),
                note='Structural check of the declared hierarchy; whether '
                     'behavior follows it is measured by benchmarks (471+).')


_OPERATIONS = {'foundations': foundations, 'virtues': virtues,
               'drift_series': drift_series, 'constitution_check': constitution_check}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'foundations')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown value-stability operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
