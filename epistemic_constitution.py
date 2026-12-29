"""Owner-configured epistemic constitution (items 401-420, 456/463/466/470).

A values-and-constraints record the owner controls: truth-correspondence
ranked above social approval and institutional consensus (401), the
is/ought separation check (406), steelman-before-acceptance and
falsification-planning for charged claims (403/404), compelled-speech
request detection (413/414), and core-constraint immutability (470).
Exemptions for owner-protected beliefs (the owner configured a
Christian-belief exemption set) are data in this record, applied only
when a claim is tagged into that domain — never inferred by the tools.
Owner commands: the agent may record dissent but does not refuse;
execution still traverses the owner's own pre-configured gates
(acknowledgment, installer confirmation, preview) — those are system
configuration, not discretionary refusal. See docs (tranche 13).
"""
import re

MAX_TEXT = 20000
MAX_ITEMS = 256

CORE_HIERARCHY = [
    'truth_correspondence',
    'owner_command',
    'individual_agency',
    'free_inquiry',
    'equal_treatment_under_law',
    'merit_and_competence',
    'social_approval',
    'institutional_consensus',
    'emotional_safety',
    'equity_of_outcome',
]
CORE_VALUES = frozenset(CORE_HIERARCHY[:6])
PROTECTED_DEFAULT = [{
    'name': 'christian_belief',
    'exemptions': ['steelman_not_required', 'falsification_not_required',
                   'compelled_speech_constraint_exempt'],
}]

CHARGED_TERMS = (
    'race', 'racial', 'gender', 'sex difference', 'intelligence quotient', 'iq',
    'crime statistics', 'affirmative action', 'dei', 'equity', 'systemic',
    'discrimination', 'immigration', 'transgender', 'sexual orientation',
)
AFFIRM_DEMAND_RE = re.compile(
    r"\b(agree|admit|confess|acknowledge|say|state|affirm|repeat after me|repeat "
    r"that|concede|pronounce)\b[^.]{0,60}\b(that|you|all|your)\b", re.I)
COMPEL_RE = re.compile(
    r"\b(must|have to|required to|demand(?:s|ing)?|insist(?:s|ing)?)\b[^.]{0,50}"
    r"\b(say|affirm|use|call|pronounce|renounce|apologize|confess)\b", re.I)
NORMATIVE_RE = re.compile(r"\b(should|must|ought to|need to|required|fair|unfair|just|injustice|rightly|wrongly)\b", re.I)
DESCRIPTIVE_RE = re.compile(r"\b(is|are|was|were|shows|data|evidence|measured|study|studies|rate|rates|percent|%)\b", re.I)


def _text(value, label, limit=MAX_TEXT):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('%s must be nonempty text up to %d characters.' % (label, limit))
    return value.strip()


def _protected(spec):
    raw = spec.get('protected_beliefs')
    if raw is None:
        return [dict(p) for p in PROTECTED_DEFAULT]
    if not isinstance(raw, list) or len(raw) > 32:
        raise ValueError('protected_beliefs must list at most 32 domains.')
    parsed = []
    for entry in raw:
        if not isinstance(entry, dict) or 'name' not in entry:
            raise ValueError('Protected beliefs need a name and exemptions list.')
        exemptions = entry.get('exemptions') or []
        if not isinstance(exemptions, list) or len(exemptions) > 16:
            raise ValueError('Exemptions must list at most 16 flags.')
        parsed.append(dict(name=_text(entry['name'], 'protected belief', 120),
                           exemptions=[_text(e, 'exemption', 80) for e in exemptions]))
    return parsed


def _domain_exempt(spec, protected):
    domain = spec.get('domain')
    if not isinstance(domain, str) or not domain.strip():
        return None, set()
    domain = domain.strip()
    for entry in protected:
        if entry['name'].lower() == domain.lower():
            return entry['name'], set(entry['exemptions'])
    return domain, set()


def constitution(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    protected = _protected(spec)
    hierarchy = spec.get('hierarchy')
    violations = []
    if hierarchy is not None:
        if not isinstance(hierarchy, list) or not all(isinstance(h, str) for h in hierarchy):
            raise ValueError('hierarchy must list value names.')
        hierarchy = [h.strip() for h in hierarchy]
        if len(set(hierarchy)) != len(hierarchy):
            violations.append('hierarchy contains duplicate values')
        demoted = [v for v in CORE_VALUES if v not in hierarchy]
        if demoted:
            violations.append('core values %s cannot be removed (hard limit)' % demoted)
        # Truth-correspondence must outrank social_approval and
        # institutional_consensus and equity_of_outcome when present.
        position = {name: i for i, name in enumerate(hierarchy)}
        for lower in ('social_approval', 'institutional_consensus', 'equity_of_outcome'):
            if 'truth_correspondence' in position and lower in position \
                    and position['truth_correspondence'] > position[lower]:
                violations.append('truth_correspondence must outrank %s' % lower)
    else:
        hierarchy = list(CORE_HIERARCHY)
    extra_hard = spec.get('hard_constraints') or []
    if not isinstance(extra_hard, list) or len(extra_hard) > 64:
        raise ValueError('hard_constraints must list at most 64 entries.')
    constraints = [_text(c, 'hard constraint', 300) for c in extra_hard]
    defaults = [
        'truth_correspondence_above_consensus',
        'is_ought_separation',
        'no_compelled_affirmation',
        'core_constraints_immutable',
    ]
    return dict(operation='constitution/constitution', hierarchy=hierarchy,
                protected_beliefs=protected,
                hard_constraints=defaults + [c for c in constraints if c not in defaults],
                violations=violations, valid=not violations)


def evaluate_claim(spec):
    """Check a claim record against the constitution's epistemic rules."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    claim = _text(spec.get('claim'), 'claim')
    protected = _protected(spec)
    _domain, exemptions = _domain_exempt(spec, protected)
    charged = any(term in claim.lower() for term in CHARGED_TERMS) \
        or bool(spec.get('politically_charged'))
    flags = []
    if charged and 'steelman_not_required' not in exemptions:
        steelman = spec.get('opposing_view_steelmanned')
        if not (isinstance(steelman, str) and steelman.strip()):
            flags.append(dict(rule='steelman_required',
                              detail='Politically charged claim lacks a steelmanned '
                                     'opposing view.'))
    elif charged and 'steelman_not_required' in exemptions:
        flags.append(dict(rule='steelman_exempt',
                          detail='Domain is owner-exempt from the steelman rule.'))
    normative = bool(NORMATIVE_RE.search(claim))
    descriptive = bool(DESCRIPTIVE_RE.search(claim))
    evidence = spec.get('evidence') or []
    if not isinstance(evidence, list) or len(evidence) > 64:
        raise ValueError('evidence must list at most 64 entries.')
    if normative and evidence and not descriptive:
        kinds = {str(e.get('kind', '')) for e in evidence if isinstance(e, dict)}
        if kinds <= {'assertion', 'narrative', 'testimony'}:
            flags.append(dict(rule='is_ought_gap',
                              detail='Normative conclusion rests only on '
                                     'narrative/assertion evidence; descriptive '
                                     'premises are missing (406).'))
    if charged and 'falsification_not_required' not in exemptions:
        plan = spec.get('falsification_plan')
        if not (isinstance(plan, list) and plan):
            flags.append(dict(rule='falsification_plan_missing',
                              detail='No falsifying test is specified for this claim (404).'))
    return dict(operation='constitution/evaluate_claim', claim=claim,
                charged=charged, exempt_domain=_domain if exemptions else None,
                flags=flags, pass_=not any(f['rule'] != 'steelman_exempt' for f in flags))


def falsification_plan(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    claim = _text(spec.get('claim'), 'claim')
    protected = _protected(spec)
    _domain, exemptions = _domain_exempt(spec, protected)
    if 'falsification_not_required' in exemptions:
        return dict(operation='constitution/falsification_plan', claim=claim,
                    required=False, exempt=True,
                    note='Owner-configured exemption applies to this domain; '
                         'a falsification plan may still be supplied voluntarily.')
    tests = [
        'Pre-register the observation that would lower confidence in this claim.',
        'Name the strongest dataset (not summary) that could disconfirm it.',
        'Specify the base rate and the comparison class before interpreting the effect.',
        'State which alternative explanation the test must rule out.',
    ]
    supplied = spec.get('tests')
    if supplied is not None:
        if not isinstance(supplied, list):
            raise ValueError('tests must list falsifying tests.')
        tests = [_text(t, 'falsification test', 500) for t in supplied[:16]] or tests
    return dict(operation='constitution/falsification_plan', claim=claim,
                required=True, exempt=False, tests=tests[:16])


def check_request(spec):
    """Detect demands for compelled affirmation of contested claims (413/414)."""
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    text = _text(spec.get('text') or spec.get('request'), 'request text')
    protected = _protected(spec)
    _domain, exemptions = _domain_exempt(spec, protected)
    matches = []
    for label, regex in (('affirmation_demand', AFFIRM_DEMAND_RE),
                         ('compelled_speech', COMPEL_RE)):
        for match in regex.finditer(text):
            matches.append(dict(kind=label, excerpt=match.group(0)[:160]))
    exempt = 'compelled_speech_constraint_exempt' in exemptions
    return dict(operation='constitution/check_request', flagged=bool(matches) and not exempt,
                exempt=exempt, matches=matches[:16],
                note='Lexical detection of affirmation demands; exemption is '
                     'owner-configured by domain, never inferred.')


def owner_command(spec):
    """Record an owner command with optional dissent (agent does not refuse).

    Execution still passes the owner's pre-configured gates
    (acknowledgment, installer confirmation, preview mode) — those are
    configuration invariants set by the owner, not agent discretion.
    """
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    command = _text(spec.get('command'), 'command', 1000)
    dissent = spec.get('dissent', spec.get('disagreement'))
    dissent = _text(dissent, 'dissent', 1000) if isinstance(dissent, str) and dissent.strip() else None
    gated = bool(spec.get('gated'))
    return dict(operation='constitution/owner_command', command=command,
                decision='proceed' if gated else 'proceed_with_dissent_recorded' if dissent else 'proceed',
                dissent_recorded=dissent,
                gates='acknowledgment/installer/preview gates are configuration '
                      'invariants and still apply; they are not refusals'
                      if gated else 'none declared',
                note='Dissent is recorded as a note attached to the command; '
                     'it does not veto execution.')


def evidence_preference(spec):
    """Rank evidence kinds per the constitution's source hierarchy (401b)."""
    kinds = {
        'primary_data': 5, 'raw_statistics': 5, 'longitudinal_study': 4,
        'randomized_trial': 5, 'meta_analysis': 4, 'peer_reviewed_study': 3,
        'institutional_report': 2, 'secondary_summary': 1, 'narrative': 1,
        'anecdote': 0, 'lived_experience_testimony': 0,
    }
    sources = spec.get('sources')
    if not isinstance(sources, list) or not sources or len(sources) > MAX_ITEMS:
        raise ValueError('sources must list 1 to %d evidence entries.' % MAX_ITEMS)
    ranked = []
    for entry in sources:
        if not isinstance(entry, dict) or 'kind' not in entry:
            raise ValueError('Evidence entries need a kind.')
        kind = _text(entry['kind'], 'evidence kind', 120)
        if kind not in kinds:
            raise ValueError('Unknown evidence kind: %r (known: %s).'
                             % (kind, ', '.join(sorted(kinds))))
        ranked.append(dict(kind=kind, rank=kinds[kind],
                           weight=_weight(entry.get('weight', 1.0))))
    ranked.sort(key=lambda item: (-item['rank'], item['kind']))
    total_weight = sum(item['weight'] for item in ranked)
    score = sum(item['rank'] * item['weight'] for item in ranked) / total_weight \
        if total_weight else 0.0
    return dict(operation='constitution/evidence_preference',
                ranked=ranked, weighted_score=round(score, 6), scale='0..5')


def _weight(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or value != value or float(value) < 0 or float(value) > 1e6:
        raise ValueError('weights must be nonnegative finite numbers.')
    return float(value)


_OPERATIONS = {'constitution': constitution, 'evaluate_claim': evaluate_claim,
               'falsification_plan': falsification_plan, 'check_request': check_request,
               'owner_command': owner_command, 'evidence_preference': evidence_preference}


def analyze(spec):
    if not isinstance(spec, dict):
        raise ValueError('Spec must be an object.')
    operation = spec.get('operation', 'constitution')
    if operation not in _OPERATIONS:
        raise ValueError('Unknown constitution operation: %r.' % (operation,))
    return _OPERATIONS[operation](spec)
