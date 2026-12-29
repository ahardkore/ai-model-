"""Belief bases: consistency, prioritized revision, defaults (items 206/207/214/219).

Propositional formulas are nested lists (['atom', name], ['not', f],
['and', f, g], ['or', f, g], ['imp', f, g], ['iff', f, g]). Consistency
is decided by exhaustive assignment over at most 16 atoms, so results
are exact within the bound. Revision is prioritized (AGM-inspired): a
new belief is accepted by surrendering the least-entrenched beliefs
that block it. Non-monotonic defaults ('if A and not excepted then B')
give commonsense-style inference with specificity ordering.
"""
import itertools

MAX_ATOMS = 16
MAX_FORMULAS = 64
MAX_SIZE = 200


def _atom_name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('Atom names must be short nonempty text.')
    return value.strip()


def formula_atoms(formula, budget=None):
    if budget is None:
        budget = [MAX_SIZE]
    budget[0] -= 1
    if budget[0] < 0:
        raise ValueError('Formula exceeds the size limit.')
    if not isinstance(formula, list) or not formula:
        raise ValueError('Formulas are nested lists starting with an operator.')
    op = formula[0]
    if op == 'atom' and len(formula) == 2:
        return {_atom_name(formula[1])}
    if op in ('and', 'or', 'imp', 'iff') and len(formula) == 3:
        return formula_atoms(formula[1], budget) | formula_atoms(formula[2], budget)
    if op == 'not' and len(formula) == 2:
        return formula_atoms(formula[1], budget)
    raise ValueError('Formula operator must be atom/not/and/or/imp/iff with operands.')


def evaluate(formula, assignment):
    op = formula[0]
    if op == 'atom':
        return bool(assignment.get(formula[1], False))
    if op == 'not':
        return not evaluate(formula[1], assignment)
    left = evaluate(formula[1], assignment)
    right = evaluate(formula[2], assignment)
    if op == 'and':
        return left and right
    if op == 'or':
        return left or right
    if op == 'imp':
        return (not left) or right
    return left == right  # iff


def _collect(formulas):
    if not isinstance(formulas, list) or len(formulas) > MAX_FORMULAS:
        raise ValueError('Expected a list of at most %d formulas.' % MAX_FORMULAS)
    atoms = set()
    for formula in formulas:
        atoms |= formula_atoms(formula)
    if len(atoms) > MAX_ATOMS:
        raise ValueError('At most %d distinct atoms are supported.' % MAX_ATOMS)
    return sorted(atoms)


def _satisfying(formulas, atoms):
    for combo in itertools.product((False, True), repeat=len(atoms)):
        assignment = dict(zip(atoms, combo, strict=False))
        if all(evaluate(f, assignment) for f in formulas):
            return assignment
    return None


def consistent(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    formulas = spec.get('facts') or []
    atoms = _collect(formulas)
    model = _satisfying(formulas, atoms)
    return dict(operation='belief/consistent', consistent=model is not None,
                atoms=atoms, model=model)


def _belief_list(spec):
    beliefs = spec.get('beliefs')
    if not isinstance(beliefs, list) or len(beliefs) > MAX_FORMULAS:
        raise ValueError('beliefs must be a list of at most %d entries.' % MAX_FORMULAS)
    parsed = []
    all_atoms = set()
    for entry in beliefs:
        if not isinstance(entry, dict) or 'formula' not in entry:
            raise ValueError('Each belief needs a formula and an entrenchment rank.')
        rank = entry.get('entrenchment', 0)
        if isinstance(rank, bool) or not isinstance(rank, int) or not 0 <= rank <= 1000:
            raise ValueError('Entrenchment must be an integer rank 0..1000.')
        atoms = formula_atoms(entry['formula'])
        all_atoms |= atoms
        parsed.append((rank, entry['formula']))
    if len(all_atoms) > MAX_ATOMS:
        raise ValueError('At most %d distinct atoms are supported.' % MAX_ATOMS)
    return parsed, sorted(all_atoms)


def revise(spec):
    """Prioritized revision: keep high-entrenchment beliefs, surrender low ones."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    beliefs, atoms = _belief_list(spec)
    new_formula = spec.get('new')
    new_atoms = formula_atoms(new_formula)
    atoms = sorted(set(atoms) | new_atoms)
    if len(atoms) > MAX_ATOMS:
        raise ValueError('At most %d distinct atoms are supported.' % MAX_ATOMS)
    if _satisfying([new_formula], atoms) is None:
        raise ValueError('The new belief is itself inconsistent; nothing to revise to.')
    kept = []
    surrendered = []
    for rank, formula in sorted(beliefs, key=lambda item: -item[0]):
        if _satisfying(kept + [formula, new_formula], atoms) is not None:
            kept.append(formula)
        else:
            surrendered.append(formula)
    return dict(operation='belief/revise', kept=kept, surrendered=surrendered,
                accepted=new_formula, atoms=atoms)


def contract(spec):
    """Remove a belief and anything that (with the rest) entails it."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    beliefs, atoms = _belief_list(spec)
    target_atoms = formula_atoms(spec.get('remove'))
    atoms = sorted(set(atoms) | target_atoms)
    target = spec.get('remove')
    if len(atoms) > MAX_ATOMS:
        raise ValueError('At most %d distinct atoms are supported.' % MAX_ATOMS)
    remaining = [f for _r, f in beliefs]

    def entails(base, goal):
        return _satisfying(base + [['not', goal]], atoms) is None

    removed = []
    # Surrender least-entrenched beliefs (other than the target itself)
    # until the target is no longer entailed; then drop the target too.
    ranked = sorted(beliefs, key=lambda item: item[0])
    for _rank, formula in ranked:
        if formula == target:
            continue
        trial = [f for f in remaining if f != formula]
        if _satisfying(trial, atoms) is None:
            continue
        if not entails(trial, target):
            removed.append(formula)
            remaining = trial
            break
    if target in remaining:
        remaining = [f for f in remaining if f != target]
        removed.append(target)
    return dict(operation='belief/contract', remaining=remaining, removed=removed)


def _defaults(spec):
    raw = spec.get('defaults') or []
    if not isinstance(raw, list) or len(raw) > MAX_FORMULAS:
        raise ValueError('defaults must list at most %d rules.' % MAX_FORMULAS)
    parsed = []
    atoms = set()
    for rule in raw:
        if not isinstance(rule, dict):
            raise ValueError('Each default needs if/then and optional unless/except.')
        for key in ('if', 'then'):
            if key not in rule:
                raise ValueError('Each default needs if/then.')
        entry = dict(rule)
        for key in ('if', 'then', 'unless'):
            if key in entry:
                atoms |= formula_atoms(entry[key])
        parsed.append(entry)
    return parsed, atoms


def infer(spec):
    """Default-logic style forward inference with exceptions and specificity."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    facts = spec.get('facts') or []
    atoms = set(_collect(facts))
    defaults, datoms = _defaults(spec)
    atoms |= datoms
    if len(atoms) > MAX_ATOMS:
        raise ValueError('At most %d distinct atoms are supported.' % MAX_ATOMS)
    atoms = sorted(atoms)

    def holds(formula, known):
        # Known facts are the formulas accepted so far; a formula holds
        # when it is entailed by them (small-base entailment check).
        return _satisfying(known + [formula], atoms) is not None \
            if _satisfying(known + [['not', formula]], atoms) is None else False

    known = list(facts)
    derived = []
    retracted = []
    blocked = set()  # conclusions surrendered to a more specific rule stay out
    changed = True
    rounds = 0
    while changed and rounds < 32:
        changed = False
        rounds += 1
        for rule in defaults:
            conclusion = rule['then']
            negation = conclusion[1] if conclusion[0] == 'not' else ['not', conclusion]
            if conclusion in derived or conclusion in known or str(conclusion) in blocked:
                continue
            if not holds(rule['if'], known):
                continue
            if 'unless' in rule and holds(rule['unless'], known):
                continue
            # Ordered specificity: rules are applied least- to most-specific,
            # so an applicable later rule concluding the negation retracts an
            # earlier derived conclusion (classic penguin/bird behaviour).
            if negation in derived:
                known.remove(negation)
                derived.remove(negation)
                retracted.append(negation)
                blocked.add(str(negation))
                changed = True
            known.append(conclusion)
            derived.append(conclusion)
            changed = True
    return dict(operation='belief/infer', derived=derived, retracted=retracted, facts=known)


def contradiction(spec):
    """One minimal inconsistent core (greedy deletion), or None."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    formulas = list(spec.get('facts') or [])
    atoms = _collect(formulas)
    if _satisfying(formulas, atoms) is not None:
        return dict(operation='belief/contradiction', core=None, consistent=True)
    core = list(formulas)
    index = 0
    while index < len(core):
        trial = core[:index] + core[index + 1:]
        if _satisfying(trial, atoms) is None:
            core = trial
        else:
            index += 1
    return dict(operation='belief/contradiction', core=core, consistent=False)


_OPERATIONS = {'consistent': consistent, 'revise': revise, 'contract': contract,
               'infer': infer, 'contradiction': contradiction}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'consistent')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown belief operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
