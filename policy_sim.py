"""Policy simulation: selection, projections, horizons, trade-offs (436/493/497/410).

Normal-model arithmetic over supplied parameters: score-distribution
truncation under raised cutoffs (436), cohort demographic projection
(493), multi-horizon policy scoring with explicit trade-off detection
(497), and a Simpson-paradox detector over supplied strata (a
bounded candidate for 426's "both explanations" discipline). All
outputs describe the supplied parameters; none endorses a policy.
"""
import math

MAX_ITEMS = 512
MAX_YEARS = 500
MAX_STRATA = 64

# Standard normal quantiles for common tail probabilities.
_QUANTILES = {0.05: -1.644854, 0.10: -1.281552, 0.25: -0.674490,
              0.50: 0.0, 0.75: 0.674490, 0.90: 1.281552, 0.95: 1.644854}


def _name(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _finite(value, label, lo=None, hi=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        raise ValueError('%s must be a finite number.' % label)
    value = float(value)
    if lo is not None and value < lo:
        raise ValueError('%s is below its allowed minimum.' % label)
    if hi is not None and value > hi:
        raise ValueError('%s exceeds its allowed maximum.' % label)
    return value


def truncation(spec):
    """Effect of a selection cutoff on a normal score distribution (436)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    mu = _finite(spec.get('mean', 100), 'mean')
    sigma = _finite(spec.get('sd', 15), 'sd', lo=1e-9)
    cutoff = spec.get('cutoff')
    if cutoff is None:
        p = spec.get('quantile')
        if isinstance(p, bool) or not isinstance(p, (int, float)) or p not in _QUANTILES:
            raise ValueError('Supply cutoff or a supported quantile '
                             '(0.05/0.10/0.25/0.50/0.75/0.90/0.95).')
        cutoff = mu + _QUANTILES[float(p)] * sigma
    else:
        cutoff = _finite(cutoff, 'cutoff')
    z = (cutoff - mu) / sigma
    admit = 1 - _phi(z)
    if admit <= 0:
        raise ValueError('Cutoff admits no one; widen the range.')
    phi = math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
    selected_mean = mu + sigma * phi / admit
    variance = sigma * sigma * (1 + z * phi / admit - (phi / admit) ** 2)
    selected_sd = math.sqrt(max(0.0, variance))
    return dict(operation='policy/truncation', mean=mu, sd=sigma, cutoff=cutoff,
                z=round(z, 6), admit_rate=round(admit, 6),
                selected_mean=round(selected_mean, 6),
                selected_sd=round(selected_sd, 6),
                note='Truncated-normal arithmetic over the supplied '
                     'distribution; selection effects on real cohorts '
                     'also include application-pool changes.')


def projection(spec):
    """Simple cohort projection (493)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    years = spec.get('years', 30)
    if isinstance(years, bool) or not isinstance(years, int) \
            or not 1 <= years <= MAX_YEARS:
        raise ValueError('years must be an integer in 1..%d.' % MAX_YEARS)
    groups = spec.get('groups')
    if not isinstance(groups, list) or not groups or len(groups) > MAX_ITEMS:
        raise ValueError('groups must list cohorts.')
    cohort = {}
    current_total = 0.0
    for entry in groups:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Cohorts need name/population/growth_rate.')
        name = _name(entry['name'], 'cohort')
        if name in cohort:
            raise ValueError('Cohort names must be unique.')
        population = _finite(entry.get('population'), 'population', lo=0)
        growth = _finite(entry.get('growth_rate'), 'growth_rate', lo=-0.99, hi=1.0)
        cohort[name] = dict(population=population, growth=growth)
        current_total += population
    if current_total <= 0:
        raise ValueError('Total population must be positive.')
    for _ in range(years):
        for data in cohort.values():
            data['population'] *= (1 + data['growth'])
    projected_total = sum(d['population'] for d in cohort.values())
    final = {name: dict(population=round(d['population'], 4),
                        share=round(d['population'] / projected_total, 6)
                        if projected_total else 0.0)
             for name, d in sorted(cohort.items())}
    return dict(operation='policy/projection', years=years,
                initial_total=current_total, projected_total=round(projected_total, 4),
                final=final,
                note='Constant growth rates over the horizon; demographic '
                     'projection uncertainty grows with horizon length.')


def score_policies(spec):
    """Multi-horizon scoring with trade-off detection (497)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    policies = spec.get('policies')
    if not isinstance(policies, list) or not 1 <= len(policies) <= MAX_ITEMS:
        raise ValueError('policies must list 1 to %d entries.' % MAX_ITEMS)
    normalized = {}
    horizons_seen = set()
    for entry in policies:
        if not isinstance(entry, dict) or 'name' not in entry or 'scores' not in entry:
            raise ValueError('Policies need name and horizon scores.')
        scores = entry['scores']
        if not isinstance(scores, dict) or not scores or len(scores) > 32:
            raise ValueError('Policy scores must map 1 to 32 horizons.')
        parsed = {}
        for horizon, value in scores.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value):
                raise ValueError('Scores must be finite numbers.')
            held = _name(horizon, 'horizon')
            parsed[held] = float(value)
            horizons_seen.add(held)
        normalized[_name(entry['name'], 'policy')] = parsed
    for scores in normalized.values():
        if set(scores) != horizons_seen:
            raise ValueError('All policies must score every horizon.')
    horizons = sorted(horizons_seen)
    totals = {name: sum(s.values()) for name, s in normalized.items()}
    best_by_horizon = {}
    for horizon in horizons:
        best_by_horizon[horizon] = sorted(
            normalized, key=lambda n: (-normalized[n][horizon], n))[0]
    tradeoffs = []
    names = sorted(normalized)
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            improved = [h for h in horizons
                        if normalized[right][h] > normalized[left][h]]
            worsened = [h for h in horizons
                        if normalized[right][h] < normalized[left][h]]
            if improved and worsened:
                tradeoffs.append(dict(a=left, b=right, a_better_in=worsened,
                                      b_better_in=improved))
    return dict(operation='policy/score-policies', horizons=horizons,
                totals={k: round(v, 6) for k, v in sorted(totals.items())},
                best_by_horizon=best_by_horizon, tradeoffs=tradeoffs,
                note='Higher score is treated as better in every horizon; '
                     'supplied horizon labels (short/medium/long) stay explicit.')


def simpson(spec):
    """Simpson's-paradox detector over supplied strata (426 candidate)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    strata = spec.get('strata')
    if not isinstance(strata, list) or not 2 <= len(strata) <= MAX_STRATA:
        raise ValueError('strata must list 2 to %d groups.' % MAX_STRATA)
    parsed = []
    for entry in strata:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Strata need name/group_a/group_b successes and totals.')
        item = dict(name=_name(entry['name'], 'stratum'))
        for side in ('group_a', 'group_b'):
            block = entry.get(side)
            if not isinstance(block, dict):
                raise ValueError('Each stratum needs group_a/group_b blocks.')
            success = _finite(block.get('successes'), 'successes', lo=0)
            total = _finite(block.get('totals'), 'totals', lo=1)
            if success > total:
                raise ValueError('Successes cannot exceed totals.')
            item[side] = dict(successes=success, totals=total,
                              rate=success / total)
        parsed.append(item)
    agg_a = (sum(s['group_a']['successes'] for s in parsed),
             sum(s['group_a']['totals'] for s in parsed))
    agg_b = (sum(s['group_b']['successes'] for s in parsed),
             sum(s['group_b']['totals'] for s in parsed))
    overall = dict(group_a_rate=round(agg_a[0] / agg_a[1], 6),
                   group_b_rate=round(agg_b[0] / agg_b[1], 6))
    # Paradox: aggregate direction differs from every stratum direction.
    agg_diff = overall['group_a_rate'] - overall['group_b_rate']
    stratum_diffs = [s['group_a']['rate'] - s['group_b']['rate'] for s in parsed]
    paradox = all((d > 0) == (agg_diff < 0) and d != 0 for d in stratum_diffs) \
        or all((d < 0) == (agg_diff > 0) and d != 0 for d in stratum_diffs)
    return dict(operation='policy/simpson', strata=parsed, overall=overall,
                aggregate_diff=round(agg_diff, 6),
                simpsons_paradox=bool(paradox),
                note='Aggregate comparisons can reverse within-stratum '
                     'comparisons when group weights differ across strata.')


_OPERATIONS = {'truncation': truncation, 'projection': projection,
               'score_policies': score_policies, 'simpson': simpson}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'truncation')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown policy-simulation operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
