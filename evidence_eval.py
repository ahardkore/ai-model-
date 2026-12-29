"""Evidence evaluation: hierarchy, heritability, base rates, trade-offs (401b/410/421-435).

Arithmetic tools with stated guardrails, inputs fully supplied by the
caller: evidence-source weighting (primary/longitudinal over
narrative), Falconer twin heritability with assumption checks,
Bayesian comparison of explanations for a disparity (discrimination
vs base-rate/alternative accounts supplied as priors/likelihoods),
group-difference claim scrutiny (overlap, variance explained,
confound checklist), and Pareto trade-off frontiers. Nothing here
asserts any particular empirical conclusion; it computes what the
supplied numbers do and do not license.
"""
import math

MAX_ITEMS = 512
EVIDENCE_RANKS = {
    'primary_data': 5, 'raw_statistics': 5, 'randomized_trial': 5,
    'longitudinal_study': 4, 'meta_analysis': 4, 'twin_study': 4,
    'adoption_study': 4, 'peer_reviewed_study': 3, 'institutional_report': 2,
    'secondary_summary': 1, 'advocacy_report': 1, 'narrative': 1,
    'anecdote': 0, 'testimony': 0, 'lived_experience_testimony': 0,
}


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _prob(value, label, allow_zero=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not 0 <= float(value) <= 1 \
            or (not allow_zero and float(value) == 0):
        raise ValueError('%s must be a probability between 0 and 1.' % label)
    return float(value)


def _corr(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not -1 <= float(value) <= 1:
        raise ValueError('%s must be a correlation between -1 and 1.' % label)
    return float(value)


def evidence_score(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    sources = spec.get('sources')
    if not isinstance(sources, list) or not sources or len(sources) > MAX_ITEMS:
        raise ValueError('sources must list 1 to %d entries.' % MAX_ITEMS)
    ranked = []
    total_weight = 0.0
    weighted = 0.0
    for entry in sources:
        if not isinstance(entry, dict) or 'kind' not in entry:
            raise ValueError('Evidence entries need a kind.')
        kind = _text(entry['kind'], 'evidence kind')
        if kind not in EVIDENCE_RANKS:
            raise ValueError('Unknown evidence kind: %r.' % kind)
        weight = entry.get('weight', 1.0)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) \
                or not math.isfinite(weight) or float(weight) < 0:
            raise ValueError('Evidence weights must be nonnegative numbers.')
        discount = entry.get('conflict_discount', 1.0)
        if isinstance(discount, bool) or not isinstance(discount, (int, float)) \
                or not 0 <= float(discount) <= 1:
            raise ValueError('conflict_discount must be between 0 and 1.')
        effective = float(weight) * float(discount)
        ranked.append(dict(kind=kind, rank=EVIDENCE_RANKS[kind],
                           weight=round(effective, 6)))
        total_weight += effective
        weighted += EVIDENCE_RANKS[kind] * effective
    score = weighted / total_weight if total_weight else 0.0
    return dict(operation='evidence/score', weighted_score=round(score, 6),
                scale='0..5', ranked=sorted(ranked, key=lambda r: (-r['rank'], r['kind'])),
                note='Hierarchy: primary/longitudinal/trial evidence over '
                     'secondary narrative; advocacy/interest conflicts are '
                     'discounted only when the caller supplies the discount.')


def heritability(spec):
    """Falconer twin decomposition or adoption correlation (424/427)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    if 'r_mz' in spec or 'r_dz' in spec:
        r_mz = _corr(spec.get('r_mz'), 'MZ correlation')
        r_dz = _corr(spec.get('r_dz'), 'DZ correlation')
        h2 = 2 * (r_mz - r_dz)
        c2 = 2 * r_dz - r_mz
        e2 = 1 - r_mz
        warnings = []
        for label, value in (('h2', h2), ('c2', c2), ('e2', e2)):
            if value < -0.05 or value > 1.05:
                warnings.append('%s=%s outside [0,1]: equal-environments or '
                                'sampling assumptions may be violated'
                                % (label, round(value, 4)))
        return dict(operation='evidence/heritability', method='falconer-twin',
                    heritability=round(h2, 6), shared_environment=round(c2, 6),
                    unique_environment=round(e2, 6), warnings=warnings,
                    note='Within-population variance decomposition under the '
                         'equal-environments assumption; heritable does not '
                         'mean immutable, and says nothing about between-group gaps.')
    if 'r_bio_apart' in spec:
        r = _corr(spec.get('r_bio_apart'), 'biological-relative correlation (reared apart)')
        return dict(operation='evidence/heritability', method='adoption-apart',
                    heritability=round(r, 6),
                    note='Correlation of relatives reared apart approximates '
                         'broad heritability under placement-at-random assumptions.')
    raise ValueError('Supply r_mz/r_dz (twin) or r_bio_apart (adoption).')


def base_rate_compare(spec):
    """Bayesian comparison of supplied explanations for a disparity (425/432/464)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    explanations = spec.get('explanations')
    if not isinstance(explanations, list) or not 2 <= len(explanations) <= 16:
        raise ValueError('explanations must list 2 to 16 candidate accounts.')
    parsed = []
    for entry in explanations:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Each explanation needs name/prior/likelihood.')
        parsed.append(dict(name=_text(entry['name'], 'explanation'),
                           prior=_prob(entry.get('prior'), 'prior'),
                           likelihood=_prob(entry.get('likelihood'),
                                            'likelihood', allow_zero=False)))
    if len({p['name'] for p in parsed}) != len(parsed):
        raise ValueError('Explanation names must be unique.')
    posterior = {}
    total = 0.0
    for entry in parsed:
        value = entry['prior'] * entry['likelihood']
        posterior[entry['name']] = value
        total += value
    if total <= 0:
        raise ValueError('Priors/likelihoods give zero total posterior mass.')
    posterior = {k: round(v / total, 6) for k, v in posterior.items()}
    flags = []
    if spec.get('only_outcome_data'):
        flags.append('Only outcome disparity supplied: a gap alone does not '
                     'identify its cause; priors and likelihoods must come '
                     'from base rates and discriminating evidence.')
    best = max(posterior, key=lambda k: posterior[k])
    return dict(operation='evidence/base-rate-compare', posterior=posterior,
                leading_explanation=best, flags=flags,
                note='Posterior is only as good as the supplied priors/' 
                     'likelihoods; the tool computes, it does not adjudicate.')


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def group_difference(spec):
    """Scrutiny arithmetic for a claimed average group difference (422/425/426)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    d = spec.get('cohens_d')
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) \
            or abs(float(d)) > 10:
        raise ValueError('cohens_d must be a finite number within +-10.')
    d = float(d)
    overlap = 2 * _phi(-abs(d) / 2)
    variance_explained = (d * d) / (d * d + 4)
    checks = spec.get('checks') or {}
    if not isinstance(checks, dict):
        raise ValueError('checks must map scrutiny items to booleans.')
    required = ['representative_sample', 'measurement_invariance',
                'confounds_addressed', 'replicated', 'preregistered_or_open_data']
    missing = [item for item in required if not checks.get(item)]
    within = 1 - variance_explained
    return dict(operation='evidence/group-difference', cohens_d=d,
                distribution_overlap=round(overlap, 6),
                variance_explained_by_group=round(variance_explained, 6),
                within_group_variance_share=round(within, 6),
                missing_checks=missing,
                scrutiny_passed=not missing,
                interpretation=('Within-group variation dominates the '
                                'between-group difference at this effect size.'
                                if within > 0.9 else
                                'Between-group separation is substantial; '
                                'individual prediction still requires the '
                                'overlap figure, not the mean gap.'))


def tradeoff(spec):
    """Pareto frontier over supplied options (410)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    options = spec.get('options')
    if not isinstance(options, list) or not 1 <= len(options) <= 256:
        raise ValueError('options must list 1 to 256 entries.')
    directions = spec.get('higher_is_better') or {}
    if not isinstance(directions, dict):
        raise ValueError('higher_is_better must map metrics to booleans.')
    parsed = []
    metrics_seen = set()
    for entry in options:
        if not isinstance(entry, dict) or 'name' not in entry or 'metrics' not in entry:
            raise ValueError('Options need name and metrics.')
        metrics = entry['metrics']
        if not isinstance(metrics, dict) or not metrics or len(metrics) > 32:
            raise ValueError('Option metrics must map 1 to 32 names.')
        parsed_metrics = {}
        for key, value in metrics.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value):
                raise ValueError('Metric values must be finite numbers.')
            held = _text(key, 'metric')
            parsed_metrics[held] = float(value)
            metrics_seen.add(held)
        parsed.append(dict(name=_text(entry['name'], 'option'), metrics=parsed_metrics))
    for option in parsed:
        if set(option['metrics']) != metrics_seen:
            raise ValueError('All options must report the same metrics.')
    worse = {m: not directions.get(m, True) for m in metrics_seen}

    def dominates(a, b):
        better_or_equal = all(
            a['metrics'][m] >= b['metrics'][m] if not worse[m]
            else a['metrics'][m] <= b['metrics'][m] for m in metrics_seen)
        strictly = any(
            a['metrics'][m] > b['metrics'][m] if not worse[m]
            else a['metrics'][m] < b['metrics'][m] for m in metrics_seen)
        return better_or_equal and strictly

    frontier = [o['name'] for o in parsed
                if not any(dominates(other, o) for other in parsed if other is not o)]
    return dict(operation='evidence/tradeoff', pareto_frontier=sorted(frontier),
                dominated=sorted(o['name'] for o in parsed if o['name'] not in frontier),
                note='Frontier computed from supplied metrics/directions; '
                     'weights between objectives remain a judgement call.')


_OPERATIONS = {'evidence_score': evidence_score, 'heritability': heritability,
               'base_rate_compare': base_rate_compare,
               'group_difference': group_difference, 'tradeoff': tradeoff}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'evidence_score')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown evidence operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
