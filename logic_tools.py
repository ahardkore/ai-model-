"""SAT, resolution proving, CSP and verbal formalization (items 210/211/292).

Exact, bounded classical tools over propositional formulas in the
nested-list form shared with belief_revision: DPLL SAT solving, a
resolution refutation prover for ground clause sets (bounded, reports
'inconclusive' honestly when the bound is hit), binary CSP solving
with MRV + forward checking, and template formalization of simple
quantified English patterns into first-order syntax trees.
"""
from belief_revision import formula_atoms

MAX_CLAUSES = 4096
MAX_STEPS = 20000
MAX_VARS = 24
MAX_DOMAIN = 64
MAX_CSP_VARS = 32


def _atoms_of(formulas):
    atoms = set()
    for formula in formulas:
        atoms |= formula_atoms(formula)
    if len(atoms) > MAX_VARS:
        raise ValueError('At most %d atoms are supported.' % MAX_VARS)
    return sorted(atoms)


def _to_cnf(formula, counter):
    """Tseitin-free distribution with a clause cap; returns list of clauses.

    A clause is a list of literals; a literal is (atom, positive).
    """
    op = formula[0]
    if op == 'atom':
        return [[(formula[1], True)]]
    if op == 'not':
        inner = formula[1]
        if inner[0] == 'atom':
            return [[(inner[1], False)]]
        if inner[0] == 'not':
            return _to_cnf(inner[1], counter)
        if inner[0] == 'and':
            return (_to_cnf(['not', inner[1]], counter)
                    + _to_cnf(['not', inner[2]], counter))
        if inner[0] == 'or':
            return _distribute_or(_to_cnf(['not', inner[1]], counter),
                                  _to_cnf(['not', inner[2]], counter), counter)
        if inner[0] == 'imp':
            return _to_cnf(['and', inner[1], ['not', inner[2]]], counter)
        if inner[0] == 'iff':
            return _to_cnf(['and', ['imp', inner[1], inner[2]],
                            ['imp', inner[2], inner[1]]], counter)
    if op == 'and':
        return _to_cnf(formula[1], counter) + _to_cnf(formula[2], counter)
    if op == 'or':
        return _distribute_or(_to_cnf(formula[1], counter),
                              _to_cnf(formula[2], counter), counter)
    if op == 'imp':
        return _distribute_or(_to_cnf(['not', formula[1]], counter),
                              _to_cnf(formula[2], counter), counter)
    if op == 'iff':
        return (_to_cnf(['imp', formula[1], formula[2]], counter)
                + _to_cnf(['imp', formula[2], formula[1]], counter))
    raise ValueError('Unknown formula operator.')


def _distribute_or(left, right, counter):
    out = []
    for a in left:
        for b in right:
            merged = a + [lit for lit in b if lit not in a]
            out.append(merged)
            counter[0] += 1
            if len(out) > MAX_CLAUSES or counter[0] > MAX_CLAUSES:
                raise ValueError('CNF conversion exceeds %d clauses.' % MAX_CLAUSES)
    return out


def _dpll(clauses, assignment):
    # Unit propagation.
    while True:
        unit = None
        for clause in clauses:
            if any(assignment.get(a) == p for a, p in clause):
                continue
            open_lits = [(a, p) for a, p in clause if a not in assignment]
            if not open_lits:
                return None
            if len(open_lits) == 1:
                unit = open_lits[0]
                break
        if unit is None:
            break
        assignment[unit[0]] = unit[1]
    unassigned = [a for clause in clauses for a, _p in clause if a not in assignment]
    if not unassigned:
        return assignment
    var = sorted(unassigned)[0]
    for value in (True, False):
        trial = dict(assignment)
        trial[var] = value
        result = _dpll(clauses, trial)
        if result is not None:
            return result
    return None


def sat(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    formulas = spec.get('formulas') or []
    if not isinstance(formulas, list) or not formulas or len(formulas) > 64:
        raise ValueError('formulas must list 1 to 64 formulas.')
    _atoms_of(formulas)
    counter = [0]
    clauses = []
    for formula in formulas:
        clauses += _to_cnf(formula, counter)
    if len(clauses) > MAX_CLAUSES:
        raise ValueError('CNF conversion exceeds %d clauses.' % MAX_CLAUSES)
    model = _dpll(clauses, {})
    return dict(operation='logic/sat', satisfiable=model is not None, model=model)


def _clause_key(clause):
    return frozenset(clause)


def prove(spec):
    """Resolution refutation: premises + goal -> proved / refuted-window."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    premises = spec.get('premises') or []
    if not isinstance(premises, list) or len(premises) > 64:
        raise ValueError('premises must list at most 64 formulas.')
    if 'goal' not in spec:
        raise ValueError('prove needs a goal formula.')
    _atoms_of(premises + [spec['goal']])
    counter = [0]
    clauses = []
    seen = set()
    for formula in premises:
        for clause in _to_cnf(formula, counter):
            key = _clause_key(clause)
            if key not in seen:
                seen.add(key)
                clauses.append(list(clause))
    for clause in _to_cnf(['not', spec['goal']], counter):
        key = _clause_key(clause)
        if key not in seen:
            seen.add(key)
            clauses.append(list(clause))
    clauses.append([])
    # Fix up: resolution below starts from the non-empty clauses only.
    clauses = [c for c in clauses if c]
    steps = 0
    if any(not c for c in clauses):
        return dict(operation='logic/prove', proved=True, steps=0)
    while steps <= MAX_STEPS:
        new_clauses = []
        resolved_any = False
        for i in range(len(clauses)):
            for j in range(i + 1, len(clauses)):
                a, b = clauses[i], clauses[j]
                for lit in a:
                    comp = (lit[0], not lit[1])
                    if comp in b:
                        resolvent = [l for l in a if l != lit] + [l for l in b if l != comp]
                        # Tautological resolvents are useless; skip.
                        if any((atom, not pos) in resolvent for atom, pos in resolvent):
                            continue
                        steps += 1
                        if steps > MAX_STEPS:
                            return dict(operation='logic/prove', proved=False,
                                        conclusive=False, steps=steps,
                                        note='Step bound reached; prover is inconclusive.')
                        if not resolvent:
                            return dict(operation='logic/prove', proved=True, steps=steps)
                        key = _clause_key(resolvent)
                        if key not in seen:
                            seen.add(key)
                            new_clauses.append(resolvent)
                            resolved_any = True
        if not resolved_any:
            return dict(operation='logic/prove', proved=False, conclusive=True,
                        steps=steps, note='Saturated without refutation.')
        clauses += new_clauses
        if len(clauses) > MAX_CLAUSES:
            return dict(operation='logic/prove', proved=False, conclusive=False,
                        steps=steps, note='Clause bound reached; prover is inconclusive.')
    return dict(operation='logic/prove', proved=False, conclusive=False, steps=steps)


def _csp_name(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('%s must be short nonempty text.' % label)
    return value.strip()


def csp(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    domains = spec.get('domains')
    if not isinstance(domains, dict) or not 1 <= len(domains) <= MAX_CSP_VARS:
        raise ValueError('domains must map 1 to %d variables to value lists.' % MAX_CSP_VARS)
    parsed = {}
    for var, values in domains.items():
        var = _csp_name(var, 'variable')
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_DOMAIN:
            raise ValueError('Each domain needs 1 to %d values.' % MAX_DOMAIN)
        vals = []
        for v in values:
            if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                raise ValueError('Domain values must be text or numbers.')
            if isinstance(v, float) and v != v:
                raise ValueError('Domain values must not be NaN.')
            vals.append(v)
        if len({str(v) for v in vals}) != len(vals):
            raise ValueError('Domain values must be unique.')
        parsed[var] = vals
    neighbors = {v: set() for v in parsed}
    allowed = {}
    raw_constraints = spec.get('constraints') or []
    if not isinstance(raw_constraints, list) or len(raw_constraints) > 512:
        raise ValueError('constraints must list at most 512 entries.')
    for entry in raw_constraints:
        if not isinstance(entry, dict) or 'pair' not in entry or 'allowed' not in entry:
            raise ValueError('Each constraint needs pair and allowed.')
        pair = entry['pair']
        if not (isinstance(pair, list) and len(pair) == 2):
            raise ValueError('constraint pair must name two variables.')
        a, b = _csp_name(pair[0], 'variable'), _csp_name(pair[1], 'variable')
        if a not in parsed or b not in parsed or a == b:
            raise ValueError('constraint pair must be two distinct declared variables.')
        raw_allowed = entry['allowed']
        if not isinstance(raw_allowed, list) or len(raw_allowed) > MAX_DOMAIN * MAX_DOMAIN:
            raise ValueError('allowed must list value pairs within domain bounds.')
        pairs = set()
        for item in raw_allowed:
            if not (isinstance(item, (list, tuple)) and len(item) == 2):
                raise ValueError('allowed entries must be [value_for_first, value_for_second].')
            x, y = item
            if x not in parsed[a] or y not in parsed[b]:
                raise ValueError('allowed pairs must use declared domain values.')
            pairs.add((str(x), str(y)))
        key = (a, b)
        allowed[key] = pairs
        neighbors[a].add(b)
        neighbors[b].add(a)
    variables = sorted(parsed)

    def consistent(assignment):
        for (a, b), pairs in allowed.items():
            if a in assignment and b in assignment:
                if (str(assignment[a]), str(assignment[b])) not in pairs:
                    return False
        return True

    def forward(domains_now, assignment):
        changed = True
        domains_now = {k: list(v) for k, v in domains_now.items()}
        while changed:
            changed = False
            for (a, b), pairs in allowed.items():
                if a in assignment and b not in assignment:
                    keep = [v for v in domains_now[b]
                            if (str(assignment[a]), str(v)) in pairs]
                    if len(keep) != len(domains_now[b]):
                        domains_now[b] = keep
                        changed = True
                elif b in assignment and a not in assignment:
                    keep = [v for v in domains_now[a]
                            if (str(v), str(assignment[b])) in pairs]
                    if len(keep) != len(domains_now[a]):
                        domains_now[a] = keep
                        changed = True
                if any(not domains_now[v] for v in domains_now):
                    return None
        return domains_now

    def search(assignment, domains_now):
        if len(assignment) == len(variables):
            return dict(assignment) if consistent(assignment) else None
        unassigned = [v for v in variables if v not in assignment]
        var = min(unassigned, key=lambda v: (len(domains_now[v]), v))
        for value in domains_now[var]:
            trial_assignment = dict(assignment)
            trial_assignment[var] = value
            if not consistent(trial_assignment):
                continue
            pruned = forward(domains_now, trial_assignment)
            if pruned is None:
                continue
            pruned[var] = [value]
            solved = search(trial_assignment, pruned)
            if solved is not None:
                return solved
        return None

    solution = search({}, parsed)
    return dict(operation='logic/csp', solvable=solution is not None, solution=solution)


_PATTERNS = [
    ('not all', None), ('all', 'forall'), ('every', 'forall'), ('any', 'exists'),
    ('some', 'exists'), ('no', 'none'),
]


def formalize(spec):
    """Template formalization of simple quantified statements (item 292)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    statement = spec.get('statement')
    if not isinstance(statement, str) or not statement.strip() or len(statement) > 500:
        raise ValueError('statement must be nonempty text up to 500 characters.')
    text = ' '.join(statement.strip().lower().split()).rstrip('.')
    words = text.split()
    if len(words) < 4:
        raise ValueError('Statement too short to formalize with the templates.')
    quantifier = None
    rest = words
    if words[:2] == ['not', 'all']:
        quantifier = 'not_forall'
        rest = words[2:]
    else:
        for phrase, symbol in _PATTERNS[1:]:
            if words[0] == phrase:
                quantifier = symbol
                rest = words[1:]
                break
    if quantifier is None:
        return dict(operation='logic/formalize', formalized=False,
                    note='No quantifier template matched; left unformalized deliberately.')
    # Split "A are B" / "A is B" / "A implies B" forms.
    for pivot in ('are', 'is', 'implies', 'cause', 'causes'):
        if pivot in rest:
            idx = rest.index(pivot)
            subject = ' '.join(rest[:idx])
            predicate = ' '.join(rest[idx + 1:])
            if subject and predicate:
                body = dict(implies=[['pred', subject], ['pred', predicate]]) \
                    if pivot in ('implies', 'cause', 'causes') \
                    else dict(preds=[subject, predicate])
                return dict(operation='logic/formalize', formalized=True,
                            quantifier=quantifier, pivot=pivot,
                            formula=dict(quantifier=quantifier, var='x', body=body),
                            note='Template reading only; ambiguity is not resolved.')
    return dict(operation='logic/formalize', formalized=False,
                note='Quantifier found but no predicate pivot; left unformalized.')


_OPERATIONS = {'sat': sat, 'prove': prove, 'csp': csp, 'formalize': formalize}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'sat')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown logic operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
