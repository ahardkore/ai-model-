"""Information measures, emergence, unification, dimensions (295-299).

Shannon entropy and mutual information over supplied samples;
Kolmogorov-complexity approximations via zlib/LZW lengths and the
normalized compression distance; elementary cellular automata with
entropy/compressibility emergence proxies; polynomial normal-form
unification (exact for +,-,* and small powers) with seeded numeric
equivalence fallback; and dimensional-analysis checking with unit
conversion over declared unit definitions.
"""
import math
import random
import zlib
from collections import Counter

MAX_SAMPLES = 100_000
MAX_TEXT = 200_000
MAX_UNITS = 128
MAX_EXPR = 200


def _text(value, label):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ValueError('%s must be text up to %d characters.' % (label, MAX_TEXT))
    return value


def _entropy_from_counts(counts):
    total = sum(counts.values())
    if not total:
        return 0.0
    return -sum((c / total) * math.log2(c / total) for c in counts.values() if c)


def entropy(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    if 'distribution' in spec:
        dist = spec['distribution']
        if not isinstance(dist, dict) or not dist or len(dist) > 4096:
            raise ValueError('distribution must map outcomes to probabilities.')
        probs = {}
        for key, value in dist.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or float(value) < 0:
                raise ValueError('Probabilities must be nonnegative numbers.')
            probs[str(key)] = float(value)
        total = sum(probs.values())
        if total <= 0:
            raise ValueError('Probabilities must have positive total.')
        probs = {k: v / total for k, v in probs.items()}
        value = -sum(p * math.log2(p) for p in probs.values() if p > 0)
        return dict(operation='complexity/entropy', entropy_bits=round(value, 8),
                    outcomes=len(probs), max_bits=round(math.log2(len(probs)), 8)
                    if len(probs) > 1 else 0.0)
    values = spec.get('values')
    if not isinstance(values, list) or not values or len(values) > MAX_SAMPLES:
        raise ValueError('values must list 1 to %d samples.' % MAX_SAMPLES)
    counts = Counter(str(v) for v in values)
    value = _entropy_from_counts(counts)
    return dict(operation='complexity/entropy', entropy_bits=round(value, 8),
                outcomes=len(counts), n=len(values))


def mutual_information(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    pairs = spec.get('pairs')
    if not isinstance(pairs, list) or not pairs or len(pairs) > MAX_SAMPLES:
        raise ValueError('pairs must list 1 to %d [x, y] samples.' % MAX_SAMPLES)
    parsed = []
    for pair in pairs:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            raise ValueError('Each sample must be an [x, y] pair.')
        parsed.append((str(pair[0]), str(pair[1])))
    n = len(parsed)
    cx = Counter(x for x, _y in parsed)
    cy = Counter(y for _x, y in parsed)
    cxy = Counter(parsed)
    mi = 0.0
    for (x, y), c in cxy.items():
        pxy = c / n
        mi += pxy * math.log2(pxy / ((cx[x] / n) * (cy[y] / n)))
    return dict(operation='complexity/mutual-information',
                mutual_information_bits=round(mi, 8),
                entropy_x=round(_entropy_from_counts(cx), 8),
                entropy_y=round(_entropy_from_counts(cy), 8), n=n)


def _lzw_length(data):
    if not data:
        return 0
    dictionary = {bytes([b]): b for b in range(256)}
    w = b''
    codes = 0
    next_code = 256
    for byte in data:
        wc = w + bytes([byte])
        if wc in dictionary:
            w = wc
        else:
            codes += 1
            dictionary[wc] = next_code
            next_code += 1
            w = bytes([byte])
    if w:
        codes += 1
    return codes


def kolmogorov(spec):
    """Compression-based complexity approximations (item 298)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    a_text = _text(spec.get('a'), 'a')
    result = dict(operation='complexity/kolmogorov')
    a_bytes = a_text.encode('utf-8')
    result['a'] = dict(bytes=len(a_bytes), zlib=len(zlib.compress(a_bytes, 9)),
                       lzw_codes=_lzw_length(a_bytes))
    if 'b' in spec and spec['b'] is not None:
        b_text = _text(spec['b'], 'b')
        b_bytes = b_text.encode('utf-8')
        joined = zlib.compress(a_bytes + b_bytes, 9)
        ca = len(zlib.compress(a_bytes, 9))
        cb = len(zlib.compress(b_bytes, 9))
        denom = max(ca, cb)
        ncd = (len(joined) - min(ca, cb)) / denom if denom else 0.0
        result['b'] = dict(bytes=len(b_bytes), zlib=cb, lzw_codes=_lzw_length(b_bytes))
        result['normalized_compression_distance'] = round(max(0.0, min(2.0, ncd)), 6)
        result['note'] = ('NCD is a similarity heuristic, not Kolmogorov '
                         'complexity (which is uncomputable).')
    return result


def automaton(spec):
    """Elementary cellular automaton with emergence proxies (296)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    rule = spec.get('rule')
    if isinstance(rule, bool) or not isinstance(rule, int) or not 0 <= rule <= 255:
        raise ValueError('rule must be an elementary CA rule number 0 to 255.')
    width = spec.get('width', 64)
    if isinstance(width, bool) or not isinstance(width, int) or not 3 <= width <= 512:
        raise ValueError('width must be an integer 3 to 512.')
    steps = spec.get('steps', 64)
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= 512:
        raise ValueError('steps must be an integer 1 to 512.')
    initial = spec.get('initial')
    if initial is None:
        row = [0] * width
        row[width // 2] = 1
    else:
        if not isinstance(initial, str) or len(initial) != width \
                or any(c not in '01' for c in initial):
            raise ValueError('initial must be a 0/1 string of length width.')
        row = [int(c) for c in initial]
    history = []
    densities = []
    entropies = []
    for _step in range(steps):
        densities.append(round(sum(row) / width, 6))
        entropies.append(round(_entropy_from_counts(Counter(row)), 6))
        nxt = []
        for i in range(width):
            code = (row[i - 1] << 2) | (row[i] << 1) | row[(i + 1) % width]
            nxt.append((rule >> code) & 1)
        row = nxt
        history.append(''.join(str(v) for v in row))
    final = history[-1] if history else ''
    return dict(operation='complexity/automaton', rule=rule, width=width, steps=steps,
                final_density=round(sum(row) / width, 6),
                entropy_first=entropies[0] if entropies else 0.0,
                entropy_last=entropies[-1] if entropies else 0.0,
                zlib_final=len(zlib.compress(final.encode(), 9)),
                final_row=final[:512],
                note='Emergence proxies: density drift, local entropy and '
                     'final-row compressibility over the run.')


# ---- polynomial normal forms for unification (295) ----

def _poly_const(c):
    return {(): float(c)} if c else {}


def _poly_var(name):
    return {(name,): 1.0}


def _mono_mul(a, b):
    return tuple(sorted(a + b))


def _poly_add(p, q, sign=1.0):
    out = dict(p)
    for mono, coeff in q.items():
        out[mono] = out.get(mono, 0.0) + sign * coeff
        if abs(out[mono]) < 1e-12:
            del out[mono]
    return out


def _poly_mul(p, q):
    out = {}
    for ma, ca in p.items():
        for mb, cb in q.items():
            mono = _mono_mul(ma, mb)
            if len(mono) > 24:
                raise ValueError('Monomial degree exceeds bounds.')
            out[mono] = out.get(mono, 0.0) + ca * cb
    return {m: c for m, c in out.items() if abs(c) > 1e-12}


def _poly_pow(p, n):
    result = _poly_const(1.0)
    for _ in range(n):
        result = _poly_mul(result, p)
        if len(result) > 512:
            raise ValueError('Expansion exceeds 512 terms.')
    return result


def _to_poly(expr, budget):
    budget[0] -= 1
    if budget[0] < 0:
        raise ValueError('Expression exceeds size bounds.')
    if isinstance(expr, (int, float)) and not isinstance(expr, bool):
        return _poly_const(float(expr))
    if isinstance(expr, str):
        if not expr.strip() or len(expr) > 80:
            raise ValueError('Variable names must be short nonempty text.')
        return _poly_var(expr.strip())
    if isinstance(expr, list) and expr:
        op = expr[0]
        if op in ('+', '-', '*') and len(expr) == 3:
            left = _to_poly(expr[1], budget)
            right = _to_poly(expr[2], budget)
            if op == '+':
                return _poly_add(left, right)
            if op == '-':
                return _poly_add(left, right, -1.0)
            return _poly_mul(left, right)
        if op == 'neg' and len(expr) == 2:
            return _poly_add({}, _to_poly(expr[1], budget), -1.0)
        if op == '^' and len(expr) == 3:
            base = _to_poly(expr[1], budget)
            power = expr[2]
            if isinstance(power, bool) or not isinstance(power, int) or not 0 <= power <= 4:
                raise ValueError('Power must be an integer 0 to 4 for normal forms.')
            return _poly_pow(base, power)
    raise ValueError('Expression must be numbers, variable names, or [+,-,*,^,neg] lists.')


def _poly_string(poly):
    if not poly:
        return '0'
    terms = []
    for mono in sorted(poly):
        coeff = poly[mono]
        if not mono:
            terms.append('%g' % coeff)
        else:
            counts = Counter(mono)
            var_part = '*'.join(v if c == 1 else '%s^%d' % (v, c)
                                for v, c in sorted(counts.items()))
            terms.append(var_part if coeff == 1 else '%g*%s' % (coeff, var_part))
    return ' + '.join(terms).replace('+ -', '- ')


def _eval_expr(expr, assignment):
    if isinstance(expr, (int, float)):
        return float(expr)
    if isinstance(expr, str):
        return assignment[expr]
    op = expr[0]
    if op == '+':
        return _eval_expr(expr[1], assignment) + _eval_expr(expr[2], assignment)
    if op == '-':
        return _eval_expr(expr[1], assignment) - _eval_expr(expr[2], assignment)
    if op == '*':
        return _eval_expr(expr[1], assignment) * _eval_expr(expr[2], assignment)
    if op == 'neg':
        return -_eval_expr(expr[1], assignment)
    if op == '^':
        return _eval_expr(expr[1], assignment) ** expr[2]
    if op == '/' and len(expr) == 3:
        return _eval_expr(expr[1], assignment) / _eval_expr(expr[2], assignment)
    raise ValueError('Unsupported expression form.')


def _variables(expr, out):
    if isinstance(expr, str):
        out.add(expr)
    elif isinstance(expr, list):
        for part in expr[1:]:
            _variables(part, out)


def unify(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    lhs, rhs = spec.get('lhs'), spec.get('rhs')
    if lhs is None or rhs is None:
        raise ValueError('unify needs lhs and rhs expressions.')
    try:
        left_poly = _to_poly(lhs, [MAX_EXPR])
        right_poly = _to_poly(rhs, [MAX_EXPR])
        diff = _poly_add(left_poly, right_poly, -1.0)
        return dict(operation='complexity/unify', equivalent=not diff,
                    method='polynomial-normal-form',
                    difference=_poly_string(diff))
    except ValueError as first_error:
        # Fallback: seeded numeric equivalence over the variable union.
        variables = set()
        _variables(lhs, variables)
        _variables(rhs, variables)
        if len(variables) > 8:
            raise ValueError(str(first_error)) from None
        rng = random.Random(20261229)
        trials = 0
        for _ in range(200):
            assignment = {v: rng.uniform(0.5, 2.0) for v in sorted(variables)}
            try:
                lv = _eval_expr(lhs, assignment)
                rv = _eval_expr(rhs, assignment)
            except (ZeroDivisionError, OverflowError):
                continue
            trials += 1
            if abs(lv - rv) > 1e-6 * max(1.0, abs(lv), abs(rv)):
                return dict(operation='complexity/unify', equivalent=False,
                            method='numeric-sampling', trials=trials,
                            counterexample={k: round(v, 6) for k, v in assignment.items()},
                            note='Numeric evidence only.')
        return dict(operation='complexity/unify', equivalent=True,
                    method='numeric-sampling', trials=trials,
                    note='Numeric evidence only; not a proof.')


def _dims_of_term(units, term):
    if not isinstance(term, dict) or 'unit' not in term:
        raise ValueError('Terms need a unit name.')
    name = term['unit']
    if not isinstance(name, str) or name not in units:
        raise ValueError('Unknown unit: %r.' % (name,))
    power = term.get('power', 1)
    if isinstance(power, bool) or not isinstance(power, (int, float)) \
            or not math.isfinite(power) or abs(float(power)) > 12:
        raise ValueError('Unit powers must be numbers within +-12.')
    return {dim: exp * float(power) for dim, exp in units[name].items()}


def _expression_dims(units, terms, label):
    if not isinstance(terms, list) or len(terms) > 32:
        raise ValueError('%s must list at most 32 unit terms.' % label)
    dims = {}
    for term in terms:
        for dim, exp in _dims_of_term(units, term).items():
            dims[dim] = dims.get(dim, 0.0) + exp
            if abs(dims[dim]) < 1e-12:
                del dims[dim]
    return dims


def dimensions(spec):
    """Dimensional consistency and unit conversion (item 299)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    units = spec.get('units')
    if not isinstance(units, dict) or not units or len(units) > MAX_UNITS:
        raise ValueError('units must map 1 to %d names to dimension maps.' % MAX_UNITS)
    parsed_units = {}
    for name, dims in units.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 40 \
                or not isinstance(dims, dict):
            raise ValueError('Unit definitions need names and dimension maps.')
        parsed = {}
        for dim, exp in dims.items():
            if not isinstance(dim, str) or not dim.strip() or len(dim) > 8 \
                    or isinstance(exp, bool) or not isinstance(exp, (int, float)):
                raise ValueError('Dimensions map short names to numeric exponents.')
            parsed[dim] = float(exp)
        parsed_units[name.strip()] = parsed
    if 'lhs' in spec and 'rhs' in spec:
        left = _expression_dims(parsed_units, spec['lhs'], 'lhs')
        right = _expression_dims(parsed_units, spec['rhs'], 'rhs')
        equal = set(left) == set(right) and all(abs(left[k] - right[k]) < 1e-9 for k in left)
        return dict(operation='complexity/dimensions', consistent=equal,
                    lhs_dims=left, rhs_dims=right)
    if 'from' in spec and 'to' in spec:
        value = spec.get('value')
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise ValueError('value must be a finite number.')
        factors = spec.get('factors') or {}
        if not isinstance(factors, dict):
            raise ValueError('factors must map unit names to scale factors to a base unit.')
        src, dst = spec['from'], spec['to']
        if src not in parsed_units or dst not in parsed_units:
            raise ValueError('from/to must be declared units.')
        if parsed_units[src] != parsed_units[dst]:
            raise ValueError('Cannot convert between different dimensions.')
        try:
            converted = float(value) * float(factors[src]) / float(factors[dst])
        except (KeyError, TypeError, ValueError):
            raise ValueError('factors must give both units relative to a common base.') from None
        return dict(operation='complexity/dimensions', converted=converted,
                    same_dimensions=True)
    raise ValueError('dimensions needs lhs+rhs terms or a from/to conversion.')


_OPERATIONS = {'entropy': entropy, 'mutual_information': mutual_information,
               'kolmogorov': kolmogorov, 'automaton': automaton,
               'unify': unify, 'dimensions': dimensions}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'entropy')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown complexity operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
