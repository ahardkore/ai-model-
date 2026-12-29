"""Argumentation semantics, dialectic structuring, rhetoric scoring (216/217/273).

Dung-style abstract argumentation: arguments attack each other, and
acceptability is computed exactly — grounded extension by fixpoint,
preferred extensions by maximal admissible sets (bounded to 16
arguments). The dialectic operation structures a thesis, its strongest
antithesis, and a synthesis from the grounded survivors. Rhetoric
scoring is transparent feature counting (evidence markers, authority
markers, affect words), reported as signals, not authority.
"""
import itertools
import re

MAX_ARGUMENTS = 16
MAX_ATTACKS = 256
EMOTION_WORDS = frozenset({
    'angry', 'afraid', 'fear', 'hate', 'love', 'hope', 'desperate', 'outrage',
    'shame', 'pride', 'terrifying', 'wonderful', 'horrible', 'amazing', 'furious',
    'joy', 'sorrow', 'dread', 'admire', 'despise',
})
EVIDENCE_RE = re.compile(r'\b\d+(?:\.\d+)?\s*(%|percent|kg|km|m|cm|mm|s|sec|seconds|minutes|hours|days|years|x)\b|\bstudy|studies|data|experiment|measured|trial|sample\b', re.I)
AUTHORITY_RE = re.compile(r'\baccord(?:ing)? to\b|\bpeer-reviewed\b|\buniversity\b|\binstitute\b|\bjournal\b|\bmeta-analysis\b|\bcitation\b|\b\w+ et al\b', re.I)


def _name(value, label='argument'):
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError('%s names must be short nonempty text.' % label.capitalize())
    return value.strip()


def _framework(spec):
    arguments = spec.get('arguments')
    if not isinstance(arguments, list) or not 1 <= len(arguments) <= MAX_ARGUMENTS:
        raise ValueError('arguments must list 1 to %d names.' % MAX_ARGUMENTS)
    names = [_name(a) for a in arguments]
    if len(set(names)) != len(names):
        raise ValueError('Argument names must be unique.')
    texts = {}
    raw_texts = spec.get('texts') or {}
    if not isinstance(raw_texts, dict):
        raise ValueError('texts must map argument names to statement text.')
    for name, text in raw_texts.items():
        if name not in names or not isinstance(text, str) or len(text) > 2000:
            raise ValueError('texts must give bounded text for declared arguments.')
        texts[name] = text
    attacks = []
    raw_attacks = spec.get('attacks') or []
    if not isinstance(raw_attacks, list) or len(raw_attacks) > MAX_ATTACKS:
        raise ValueError('attacks must list at most %d pairs.' % MAX_ATTACKS)
    for pair in raw_attacks:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            raise ValueError('Attacks must be [attacker, attacked] pairs.')
        attacker, attacked = _name(pair[0]), _name(pair[1])
        if attacker not in names or attacked not in names:
            raise ValueError('Attack endpoints must be declared arguments.')
        attacks.append((attacker, attacked))
    return names, attacks, texts


def _grounded(names, attacks):
    attacks_set = set(attacks)
    attackers = {n: set() for n in names}
    for attacker, attacked in attacks:
        attackers[attacked].add(attacker)
    accepted = set()
    changed = True
    while changed:
        changed = False
        for name in names:
            if name in accepted:
                continue
            # Defended: every attacker is counter-attacked by an accepted
            # argument (vacuously true when nothing attacks it).
            if all(any((x, a) in attacks_set for x in accepted) for a in attackers[name]):
                accepted.add(name)
                changed = True
    return accepted


def _extensions(names, attacks):
    attacks_set = set(attacks)

    def admissible(candidate):
        cand = set(candidate)
        for a in cand:
            for attacker, attacked in attacks_set:
                if attacked == a and attacker in cand:
                    return False  # conflict-free violated
        for a in cand:
            for attacker, attacked in attacks_set:
                if attacked == a:
                    if not any((x, attacker) in attacks_set for x in cand):
                        return False  # not defended
        return True

    admissible_sets = []
    for size in range(len(names) + 1):
        for combo in itertools.combinations(names, size):
            if admissible(combo):
                admissible_sets.append(set(combo))
    preferred = []
    for cand in admissible_sets:
        if not any(cand < other for other in admissible_sets):
            preferred.append(cand)
    return preferred


def _semantics(spec):
    names, attacks, texts = _framework(spec)
    grounded = _grounded(names, attacks)
    preferred = _extensions(names, attacks)
    status = {}
    for name in names:
        if name in grounded:
            status[name] = 'grounded-in'
        elif all(name not in ext for ext in preferred):
            status[name] = 'rejected'
        elif all(name in ext for ext in preferred):
            status[name] = 'skeptically-accepted'
        else:
            status[name] = 'credulously-accepted'
    return names, attacks, texts, grounded, preferred, status


def evaluate(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, attacks, _texts, grounded, preferred, status = _semantics(spec)
    return dict(operation='argumentation/evaluate',
                grounded=sorted(grounded),
                preferred=[sorted(ext) for ext in preferred],
                status=status,
                attacks=[list(p) for p in attacks])


def dialectic(spec):
    """Thesis / strongest antithesis / synthesis from the grounded survivors."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    names, attacks, texts, grounded, _preferred, status = _semantics(spec)
    thesis = _name(spec.get('thesis'), 'thesis')
    if thesis not in names:
        raise ValueError('thesis must be a declared argument.')
    attackers = [(a, t) for a, t in attacks if t == thesis]
    # Strongest antithesis: an attacker that is itself grounded-in; else
    # the attacker attacked by the fewest grounded arguments.
    grounded_attackers = [a for a, _t in attackers if a in grounded]
    antithesis = sorted(grounded_attackers)[0] if grounded_attackers else None
    synthesis_premises = sorted(grounded)
    return dict(operation='argumentation/dialectic', thesis=thesis,
                thesis_status=status[thesis],
                antithesis=antithesis,
                antithesis_status=status[antithesis] if antithesis else None,
                synthesis=dict(accepted_premises=synthesis_premises,
                               resolution=('thesis stands' if thesis in grounded
                                           else 'thesis falls to antithesis'
                                           if antithesis else 'unresolved by grounded semantics'),
                               text=texts.get(thesis, '')))


def rhetoric(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    text = spec.get('text')
    if not isinstance(text, str) or not text.strip() or len(text) > 5000:
        raise ValueError('text must be nonempty and at most 5000 characters.')
    words = re.findall(r"[a-z']+", text.lower())
    evidence = len(EVIDENCE_RE.findall(text))
    authority = len(AUTHORITY_RE.findall(text))
    affect = sum(1 for w in words if w in EMOTION_WORDS)
    total = max(1, len(words))
    signals = []
    if evidence:
        signals.append('evidence markers: %d' % evidence)
    if authority:
        signals.append('authority markers: %d' % authority)
    if affect:
        signals.append('affect words: %d' % affect)
    return dict(operation='argumentation/rhetoric',
                logos=round(min(1.0, evidence / 5.0), 4),
                ethos=round(min(1.0, authority / 3.0), 4),
                pathos=round(min(1.0, affect / max(1, total) * 20), 4),
                word_count=len(words), signals=signals,
                note='Transparent lexical heuristics only; not a judgement of truth.')


_OPERATIONS = {'evaluate': evaluate, 'dialectic': dialectic, 'rhetoric': rhetoric}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'evaluate')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown argumentation operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
