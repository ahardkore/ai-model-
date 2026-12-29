"""Model discovery, conjecture, experiment design, scientific loop (204/233/250/291/294/300).

Candidate functional forms are fit by least squares (small exact
normal-equation solver) and ranked by BIC and deterministic 5-fold
cross-validation. Sequence conjectures test named recurrence families
against every term and report counterexamples honestly. Design picks
D-optimal points greedily for polynomial regression. The loop
operation fits on an observed prefix, tests on the remainder, and
revises to the runner-up when the holdout disagrees.
"""
import math

MAX_POINTS = 5000
MAX_TERMS = 128
FORMS = ('constant', 'linear', 'quadratic', 'sqrt', 'log', 'exponential', 'power')


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or abs(value) > 1e12:
        raise ValueError('Values must be finite numbers within bounds.')
    return float(value)


def _series(spec):
    xs = spec.get('xs')
    ys = spec.get('ys')
    if not isinstance(xs, list) or not isinstance(ys, list) or len(xs) != len(ys) \
            or not 3 <= len(xs) <= MAX_POINTS:
        raise ValueError('xs and ys must be equal-length lists of 3 to %d numbers.' % MAX_POINTS)
    return [_number(v) for v in xs], [_number(v) for v in ys]


def _solve(matrix, vector):
    n = len(vector)
    aug = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-14:
            return None
        aug[col], aug[pivot] = aug[pivot], aug[col]
        for row in range(col + 1, n):
            factor = aug[row][col] / aug[col][col]
            for k in range(col, n + 1):
                aug[row][k] -= factor * aug[col][k]
    out = [0.0] * n
    for i in range(n - 1, -1, -1):
        total = aug[i][n] - sum(aug[i][j] * out[j] for j in range(i + 1, n))
        out[i] = total / aug[i][i]
    return out


def _basis(form, x):
    if form == 'constant':
        return [1.0]
    if form == 'linear':
        return [1.0, x]
    if form == 'quadratic':
        return [1.0, x, x * x]
    if form == 'sqrt':
        return [1.0, math.sqrt(x)] if x >= 0 else None
    if form == 'log':
        return [1.0, math.log(x)] if x > 0 else None
    if form == 'exponential':
        return [1.0, x]  # fit on log(y); params converted back in _fit
    if form == 'power':
        return [1.0, x]  # fit on log-log
    return None


def _fit(form, xs, ys):
    pairs = []
    for x, y in zip(xs, ys, strict=False):
        basis = _basis(form, x)
        if basis is None:
            return None
        if form == 'exponential':
            if y <= 0:
                return None
            pairs.append((basis, math.log(y)))
        elif form == 'power':
            if x <= 0 or y <= 0:
                return None
            pairs.append(([1.0, math.log(x)], math.log(y)))
        else:
            pairs.append((basis, y))
    if len(pairs) < len(pairs[0][0]):
        return None
    dim = len(pairs[0][0])
    xtx = [[sum(p[0][i] * p[0][j] for p in pairs) for j in range(dim)] for i in range(dim)]
    xty = [sum(p[0][i] * p[1] for p in pairs) for i in range(dim)]
    params = _solve(xtx, xty)
    if params is None:
        return None
    if form == 'exponential':
        params = [math.exp(params[0]), params[1]]
    elif form == 'power':
        params = [math.exp(params[0]), params[1]]
    return params


def _predict(form, params, x):
    try:
        if form == 'constant':
            return params[0]
        if form == 'linear':
            return params[0] + params[1] * x
        if form == 'quadratic':
            return params[0] + params[1] * x + params[2] * x * x
        if form == 'sqrt':
            return params[0] + params[1] * math.sqrt(x) if x >= 0 else None
        if form == 'log':
            return params[0] + params[1] * math.log(x) if x > 0 else None
        if form == 'exponential':
            return params[0] * math.exp(params[1] * x)
        if form == 'power':
            return params[0] * (x ** params[1]) if x > 0 else None
    except OverflowError:
        return None
    return None


def _evaluate(form, xs, ys):
    params = _fit(form, xs, ys)
    if params is None:
        return None
    residuals = []
    for x, y in zip(xs, ys, strict=False):
        pred = _predict(form, params, x)
        if pred is None or not math.isfinite(pred):
            return None
        residuals.append(pred - y)
    sse = sum(r * r for r in residuals)
    n = len(xs)
    k = len(params)
    bic = n * math.log(max(sse, 1e-300) / n) + k * math.log(n)
    # Deterministic 5-fold CV.
    folds = 5
    cv_errors = []
    for fold in range(folds):
        train_x = [x for i, x in enumerate(xs) if i % folds != fold]
        train_y = [y for i, y in enumerate(ys) if i % folds != fold]
        test = [(x, y) for i, (x, y) in enumerate(zip(xs, ys, strict=False)) if i % folds == fold]
        fold_params = _fit(form, train_x, train_y)
        if fold_params is None:
            return None
        for x, y in test:
            pred = _predict(form, fold_params, x)
            if pred is None or not math.isfinite(pred):
                return None
            cv_errors.append((pred - y) ** 2)
    cv_rmse = math.sqrt(sum(cv_errors) / len(cv_errors)) if cv_errors else float('inf')
    return dict(form=form, params=[round(p, 10) for p in params],
                bic=round(bic, 4), rmse=round(math.sqrt(sse / n), 10),
                cv_rmse=round(cv_rmse, 10), n=n)


def discover(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    xs, ys = _series(spec)
    wanted = spec.get('forms') or list(FORMS)
    if not isinstance(wanted, list) or not wanted or any(f not in FORMS for f in wanted):
        raise ValueError('forms must name known forms: %s.' % ', '.join(FORMS))
    ranking = []
    for form in wanted:
        result = _evaluate(form, xs, ys)
        if result:
            ranking.append(result)
    ranking.sort(key=lambda r: (r['bic'], r['form']))
    return dict(operation='hypothesis/discover',
                best=ranking[0] if ranking else None,
                ranking=ranking,
                note='BIC primary, CV reported; exact generating form is '
                     'not identifiable from fit alone.')


def conjecture(spec):
    """Guess a recurrence for an integer/rational sequence (item 291)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    terms = spec.get('terms')
    if not isinstance(terms, list) or not 4 <= len(terms) <= MAX_TERMS:
        raise ValueError('terms must list 4 to %d numbers.' % MAX_TERMS)
    values = [_number(t) for t in terms]
    candidates = []
    # Constant difference.
    diffs = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    if len(set(diffs)) == 1 and diffs[0] != 0:
        candidates.append(dict(family='arithmetic', difference=diffs[0],
                               next=[round(values[-1] + diffs[0] * k, 10) for k in (1, 2, 3)]))
    # Constant ratio.
    if all(v != 0 for v in values[:-1]):
        ratios = [values[i + 1] / values[i] for i in range(len(values) - 1)]
        if max(ratios) - min(ratios) < 1e-9 and abs(ratios[0] - 1) > 1e-12:
            candidates.append(dict(family='geometric', ratio=round(ratios[0], 10),
                                   next=[round(values[-1] * ratios[0] ** k, 10) for k in (1, 2, 3)]))
    # Order-2 linear recurrence a*n+b solved from first 4 terms, verified.
    if len(values) >= 5:
        matrix = [[values[1], values[0]], [values[2], values[1]]]
        solved = _solve(matrix, [values[2], values[3]])
        if solved is not None:
            a, b = solved
            ok = all(abs(values[i] - (a * values[i - 1] + b * values[i - 2])) < 1e-6
                     for i in range(2, len(values)))
            if ok:
                nxt = []
                seq = list(values)
                for _ in range(3):
                    seq.append(a * seq[-1] + b * seq[-2])
                    nxt.append(round(seq[-1], 10))
                candidates.append(dict(family='linear-recurrence-order-2',
                                       coefficients=[round(a, 10), round(b, 10)], next=nxt))
    # Quadratic via second differences.
    if len(values) >= 4:
        second = [diffs[i + 1] - diffs[i] for i in range(len(diffs) - 1)]
        if len(set(second)) == 1 and second[0] != 0:
            a = second[0] / 2
            b = diffs[0] - a * (2 * 0 + 1)
            c = values[0]
            ok = all(abs(values[i] - (a * i * i + b * i + c)) < 1e-6
                     for i in range(len(values)))
            if ok:
                n = len(values)
                candidates.append(dict(family='quadratic',
                                       coefficients=[round(a, 10), round(b, 10), round(c, 10)],
                                       next=[round(a * (n + k) ** 2 + b * (n + k) + c, 10)
                                             for k in (0, 1, 2)]))
    return dict(operation='hypothesis/conjecture', candidates=candidates,
                bridges=('No named family fits every term; no conjecture '
                         'asserted.' if not candidates else
                         'Families that fit every given term; the next term '
                         'is a conjecture, not a theorem.'))


def design(spec):
    """Greedy D-optimal design points for polynomial regression (item 294)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    lo = _number(spec.get('lo', 0))
    hi = _number(spec.get('hi', 1))
    if not lo < hi:
        raise ValueError('lo must be below hi.')
    degree = spec.get('degree', 2)
    if isinstance(degree, bool) or not isinstance(degree, int) or not 0 <= degree <= 5:
        raise ValueError('degree must be an integer 0 to 5.')
    points_wanted = spec.get('points', degree + 2)
    if isinstance(points_wanted, bool) or not isinstance(points_wanted, int) \
            or not degree + 1 <= points_wanted <= 64:
        raise ValueError('points must be an integer degree+1 to 64.')
    candidates = [lo + (hi - lo) * i / 199 for i in range(200)]

    def info(points):
        dim = degree + 1
        matrix = [[sum((x ** (i + j)) for x in points) for j in range(dim)]
                  for i in range(dim)]
        det = 1.0
        for col in range(dim):
            pivot = max(range(col, dim), key=lambda r: abs(matrix[r][col]))
            if abs(matrix[pivot][col]) < 1e-300:
                return 0.0
            if pivot != col:
                matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
                det *= -1
            det *= matrix[col][col]
            for row in range(col + 1, dim):
                factor = matrix[row][col] / matrix[col][col]
                for k in range(col, dim):
                    matrix[row][k] -= factor * matrix[col][k]
        return abs(det)

    chosen = []
    remaining = list(candidates)
    current = 0.0
    for _ in range(points_wanted):
        best_x, best_det = None, -1.0
        for x in remaining:
            value = info(chosen + [x])
            if value > best_det or (value == best_det and (best_x is None or x < best_x)):
                best_det, best_x = value, x
        if best_det <= 0 and len(chosen) >= degree + 1:
            best_x = remaining[0]
            best_det = info(chosen + [best_x])
        chosen.append(best_x)
        remaining.remove(best_x)
        current = best_det
    return dict(operation='hypothesis/design', degree=degree,
                points=[round(x, 10) for x in sorted(chosen)],
                determinant=round(current, 10) if math.isfinite(current) else None,
                note='Greedy D-optimality on a 200-point grid over [%s, %s].' % (lo, hi))


def loop(spec):
    """Observe -> hypothesize -> test on holdout -> revise (item 300)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    xs, ys = _series(spec)
    split = max(3, int(len(xs) * 0.8))
    train_x, train_y = xs[:split], ys[:split]
    test_x, test_y = xs[split:], ys[split:]
    trace = []
    fitted = []
    for form in FORMS:
        result = _evaluate(form, train_x, train_y)
        if result:
            fitted.append(result)
    fitted.sort(key=lambda r: (r['bic'], r['form']))
    if not fitted:
        return dict(operation='hypothesis/loop', trace=trace, accepted=None,
                    note='No candidate form could be fit to the observed prefix.')
    trace.append(dict(stage='hypothesize', best=fitted[0]['form'],
                      bic=fitted[0]['bic']))

    def holdout_rmse(entry):
        params = entry['params']
        errors = []
        for x, y in zip(test_x, test_y, strict=False):
            pred = _predict(entry['form'], params, x)
            if pred is None or not math.isfinite(pred):
                return float('inf')
            errors.append((pred - y) ** 2)
        return math.sqrt(sum(errors) / len(errors)) if errors else float('inf')

    scored = [(holdout_rmse(entry), entry) for entry in fitted]
    scored.sort(key=lambda item: (item[0], item[1]['form']))
    best_rmse, best = scored[0]
    if best['form'] != fitted[0]['form']:
        trace.append(dict(stage='revise', from_form=fitted[0]['form'],
                          to_form=best['form'],
                          reason='holdout RMSE disagreed with training BIC'))
    trace.append(dict(stage='test', holdout_rmse=round(best_rmse, 10),
                      holdout_n=len(test_x)))
    return dict(operation='hypothesis/loop', trace=trace,
                accepted=dict(form=best['form'], params=best['params'],
                              bic=best['bic'], holdout_rmse=round(best_rmse, 10)),
                note='Present-scope automated loop over supplied data only.')


_OPERATIONS = {'discover': discover, 'conjecture': conjecture,
               'design': design, 'loop': loop}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'discover')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown hypothesis operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
